# Table conversions: `COMPU_TAB` as a fifth conversion kind

- **Status:** [the index](../README.md) says whether this was carried out, and when
- **Agreed:** the recommendation and the sketch written on
  [#99](https://github.com/Sauci/ddd/issues/99) on 2026-12-23, which the maintainer asked on
  2026-12-24 to have implemented. What is marked *this design's call* was settled in writing it:
  the sketch leaves it open, or says nothing of it.

## 1. Goal

A conversion is an identity, a linear scaling, an enumeration or a string
(`src/ddd/models/conversion.py`). An a2l another tool generated for the same data also carries
`COMPU_TAB` conversions, raw values listed beside the physical ones they stand for, and DDD has no
way to state one:

- linear is right at two points of a curve at most, so it cannot stand in for a thermistor or a
  flow sensor;
- an enum names values and keeps raw equal to physical, where a table gives numbers in a unit, which
  a tool plots, limits and reads between the points;
- the module fragment could hold a `COMPU_TAB` written by hand, but the `a2l` block of a definition
  has no key that points a record at it.

After this design, a description states a table where it states any conversion, and the a2l carries
it as a `COMPU_TAB`. The checks hold it to its storage and to what a calibration tool needs, and
everything that reads a conversion today reads it: the c templates, the language server,
`ddd compare`, the dumped dictionary and `ddd gui`.

### Not in this design

- **Physical values under a table in `ddd gui`.** The values page shows raw counts and says why
  (section 7). Table arithmetic in the page, and its inverse, can be a later branch.
- **A text default,** the a2l's `DEFAULT_VALUE`. It can follow if a real file needs one.
- `COMPU_VTAB_RANGE`, `FORM`, and textual parity with the a2l of another tool.
- A later a2l version than the 1.6.1 DDD writes.

## 2. Approaches

1. **A fifth kind of conversion (chosen, by #99).** Every check, comparison and consumer sees the
   table, because each already reads the conversion.
2. **A key of the `a2l` block naming a method of the module fragment.** Cheap, and rejected: no
   check, comparison or consumer would ever see the table.
3. **A linear approximation.** Rejected: wrong at every point but two.

## 3. What a description states

```json
{ "kind": "table", "interpolate": true, "default": -40,
  "points": [[0, -40], [1024, 25], [2048, 60], [4095, 150]] }
```

| Key | | |
| --- | --- | --- |
| `kind` | optional | `table`; `points` or `interpolate` says it |
| `points` | required | pairs of a raw value and its physical value, as the a2l lists them |
| `interpolate` | required | `true` reads a raw value between two points on the line through them, `false` only the points themselves |
| `default` | optional | the physical value a calibration tool shows for a raw value the table does not cover |

Refused when the file is read (`schema`):

- fewer than two points where the table interpolates, and none at all in any table;
- a raw value that is not above the one before it;
- a number that is not finite, or a whole one past 64 bits, as everywhere;
- a table without interpolation on a datatype that is not an integer, as an enum is: a stored float
  is almost never exactly a point;
- *this design's calls:* a number written as text or as a truth value, which the lax number type of
  a limit would read as a number; and more than 65,535 points, which the two byte count of a
  `COMPU_TAB` cannot say, as an identifier longer than the a2l carries is refused.

An interpolating table may sit on a float, and on any integer datatype.

## 4. What a table reads

- At a point, the physical value written there.
- Between two points of an interpolating table, the value of the line through them. *This design's
  call:* it is worked out exactly on the numbers as written, and rounded once. In floats, the line
  from `[0, -0.1]` to `[8, 0.7]` reads -1.4e-17 at 1, where it crosses zero, and a limit of 0 would
  then report it.
- Anywhere else the table does not cover the raw value: it reads as the default where one is
  stated, and has no reading otherwise, as an enum value no enumerator names has none.

`ddd list` and the hover state that reading beside a raw value, as they do a linear one.

**The derived limits** are the least and the greatest physical value of the points, which hold every
value an interpolating table reads too. The default stays out of them, since no tool writes it.

## 5. Checks

| Rule | Finding |
| --- | --- |
| every raw value of a point fits the storage, a member's bits among it, as an enumerator does | `init-invalid`, an error |
| stated limits stay within the derived ones, held exactly: nothing was computed | `limits-out-of-range`, a warning |
| an init reads inside the limits, as under any conversion | `init-outside-limits`, a warning |
| an init is covered by the table | `init-outside-limits`, a warning |
| the table of a calibration object can be read backwards | `table-not-invertible`, an error, new |

**An init the table does not cover** is reported whether or not a default is stated (*this design's
call*): the default is what a tool shows for a value it cannot read, not what the value means. A
note leads to the table. The values an init shares this mistake over are one finding, as for the
others.

**`table-not-invertible`** (*this design's call:* the id, and that it is an error a project may turn
down). A calibration tool turns the value typed into it back into a raw one, so one physical value
has to come from one raw value: the physical values strictly rise or strictly fall where the table
interpolates, and differ from each other where it does not. This is the reasoning behind the format
requiring a `RAT_FUNC` to be invertible (ASAM MCD-2 MC 1.7.1 section 4.7.42); it asks nothing of a
`COMPU_TAB`.

- It is asked of a parameter, a value block, an axis, a curve and a map the a2l carries, and of the
  members of a parameter-kind structure. A measurement is only read, so any table does.
- It is filed once per object, where the declaration states its conversion. Where a type fixes it,
  the finding is still the declaration's, since the same type serves a measurement well, and a note
  leads to the type. For a structure it is filed once per variable and member, naming the records,
  as the signed bitfields of a parameter are.

**Two declarations of one variable** agree on a table where `interpolate`, the default and every
point are equal as numbers, `60` and `60.0` alike. A finding or a comparison spells a table in a
length that does not grow with it, `table(4 points, interpolate=true, default=-40)`, and says where
two of them part: `first differs at points[2]: [2048, 60] != [2048, 61]`.

## 6. What the a2l carries

```text
/begin COMPU_TAB CTAB_DEGC "points of CM_TAB_DEGC" TAB_INTP 4
  0 -40
  1024 25
  2048 60
  4095 150
  DEFAULT_VALUE_NUMERIC -40
/end COMPU_TAB

/begin COMPU_METHOD CM_TAB_DEGC "table of 4 points, interpolated"
  TAB_INTP "%8.3" "degC"
  COMPU_TAB_REF CTAB_DEGC
/end COMPU_METHOD
```

- **The format** (ASAM MCD-2 MC 1.7.1 section 4.7.43, ASAP2 1.51 section 6.3.32): the name, the
  description, the type the method states, the number of pairs, the pairs, then at most one default.
- **`TAB_INTP`** where the table interpolates, **`TAB_NOINTP`** where it does not.
- **`DEFAULT_VALUE_NUMERIC`** is missing from 1.51 and present in 1.7.1. The
  [a2lfile](https://github.com/DanielT/a2lfile) crate requires 1.6.0 for it, so the 1.6.1 file DDD
  writes can most likely carry it. That is not checked against a 1.6.x text, and only a table with a
  default writes it.
- **The names** come from the unit, as those of a linear method do, and one method serves every
  object with the same table, unit and display format. *This design's calls:* the table is
  `CTAB_<unit>`, since `TAB_<unit>` could spell `TAB_INTP`, a keyword; and each method has a table of
  its own, so the two are read together.
- **The display format** is `%8.0` where the table does not interpolate and every number it can show
  is whole, `%8.3` otherwise, as a linear conversion's is.
- **The order** of the file gains the tables after the `COMPU_VTAB` records and before the methods.

`DEFAULT_VALUE_NUMERIC` joins the keywords of `src/ddd/models/a2l_keywords.py`, which DDD refuses as
the name of a variable.

## 7. What else reads a conversion

- **C:** nothing new is generated. The `conversion` of a template's view gains `interpolate`,
  `points` and `default`.
- **The language server:** completion, validation and the hover of a key come through the published
  schema. The hover of a variable gains a line of points, capped as the enumerators' is.
- **`ddd compare`:** no new rule. A changed table is `changed-interface`, an error, as any scaling
  is.
- **The dumped dictionary:** format 11, the table as the description states it.
- **`ddd gui`:**
  - The keys table and the heading of the values page say `table, 4 points`.
  - The values page reads every kind but linear as its raw count, so a table left unhandled would
    show raw counts as physical values. The choice between physical and raw is withheld and the page
    is raw, with a sentence saying why. *This design's call:* the same holds where an axis the
    object is laid against is under a table, since the page reads the breakpoints by it.
  - The plot leaves the limits out of the raw view of such an object, since it draws them where the
    conversion turns them back into raw.

## 8. Where the code lives

- **`src/ddd/models/conversion.py`:** `TableConversion`, the kind inferred, the reading, the range
  and the identity of a table. `to_physical` may now answer that a raw value has no reading, which
  its callers handle.
- **`src/ddd/models/objects.py`:** the rule on the datatype, beside the enum's and shared by the
  same three places: a definition, a structure member and a scalar type.
- **`src/ddd/analysis.py`:** section 5, each check at the places the enum's is made.
- **`src/ddd/compare.py`:** the clause that says where two tables part.
- **`src/ddd/backends/a2l/model.py`** and `templates/project.a2l.jinja`: section 6.
- **`src/ddd/backends/c/model.py`**, **`src/ddd/lsp/hover.py`**, **`src/ddd/ir.py`**,
  **`src/ddd/diagnostics.py`**: section 7, the format number and the new id.
- **`gui/src/lib/`** and `gui/src/components/ValuesGridView.tsx`: the phrase, the sentence and the
  withheld choice.

## 9. Testing

One unit test per rule, each asserting the whole message: the refusals of section 3, the readings of
section 4 at, between, before and after the points, the findings of section 5 in each place a
conversion is stated, the two records, their sharing and their names, the view, the hover, the
comparison and the dump read back. A generated a2l is read back by the suite's own reader
(`tests/a2l_reader.py`). The page's rules are pure functions tested beside their module, with a story
for the picture and a journey that opens the values of an object under a table.

The project's usual gates apply: 100 % line and branch coverage, ruff, format and mypy clean, the
whole suite with `python -m pytest`, and the page's own gate.

## 10. Documentation

- **`SPEC.md`:** the conversions of section 3, the derived limits, the checks of section 4 and the
  new id, the records of section 5.2 and the format of section 5.3.
- **`docs/file_formats/conversions.rst`:** a part on tables beside the four kinds, with a project of
  its own; `examples/demo` keeps its variables (*this design's call*), since the page's journeys,
  its pictures and the transcripts of the documentation all count on them.
- The pages that name the kinds, the records, the checks, the view of a template and the format of
  the dictionary; the published schemas; the changelog.

## 11. At a glance

| Case | Result |
| --- | --- |
| `interpolate` true, a raw value between two points | the value of the line through them |
| `interpolate` false, a raw value that is no point | the default, or no reading |
| a raw value of a point past the datatype | `init-invalid`, an error |
| a table without interpolation on `float32` | refused when read, `schema` |
| an init outside the points | `init-outside-limits`, a warning |
| a parameter whose table rises, then falls | `table-not-invertible`, an error |
| a measurement whose table rises, then falls | nothing: it is only read |
| one point changed between two deliveries | `changed-interface`, an error naming the point |
| the values page of an object under a table | raw counts, and a sentence saying why |

## 12. Left open

- **Whether a 1.6.x text states `DEFAULT_VALUE_NUMERIC`** (section 6).
- **What the other tool's tables look like:** whether they interpolate, state a default, and sit on
  measurements or on calibration objects. The design covers each of them; a `DEFAULT_VALUE` text
  would be the first thing it lacks.
- **Physical values under a table in `ddd gui`** (section 7): `gui/src/lib/numbers.ts` holds the
  rational operations an exact reading and its inverse need.
