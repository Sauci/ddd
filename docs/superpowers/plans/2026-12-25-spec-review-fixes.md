# Correcting the specification after its review of 2026-12-24

**Goal:** make `SPEC.md` fit to be the reference that the code and the documentation are then
reviewed against, before 0.12.0 is released. Its review of 2026-12-24 found thirteen places where it
was not, and 49 smaller points.

**Order of the work**, as the maintainer set it on 2026-12-24: the specification is validated
first, the code and the documentation are reviewed against it next, and only then is a release
triggered.

**Where it stands:** every finding is answered in `SPEC.md`, on the branch
`docs/spec-review-corrections`, and so is what an independent review of the corrected text found.
Three of the answers bind the tool to what it does not do yet, so the specification is ahead of the
tool in three places until the code follows. They are the first entries of *Left open*.

**The review:** one read of `SPEC.md` at `986c687c`, 4,001 lines, with the text held against the
tool - the registry of checks, the eight schemas, every option of every command, the CMake keywords,
and about a hundred small projects run through the commands, some with an image compiled for the
purpose. Three independent readers took a part each, one at a time, and each of their 48 findings
was verified against the text and the tool before it counted. The report is not kept in the
repository; the tables below carry each finding in a line, under the number it has there: 1 to 13,
and S1 to S49.

**The review of the corrections:** one reader, given the branch and none of its author's
reasoning, held the corrected text against the tool once more - about seventy small projects and a
dozen images, every link of the document, every requirement word and every use of the new term. It
found no sentence that the tool contradicts beside the three rules the tool owes, and fourteen
points in the text itself, which *What the review of the corrections found* lists with their
answers.

**Tech stack:** Markdown and pytest. Eleven test files read `SPEC.md` and hold sentences of it to
their words, `tests/test_documentation.py` most of them.

## Global constraints

- A sentence of `SPEC.md` that a test holds changes together with that test, in one commit, and the
  eleven test files are run after every batch of corrections.
- The scope is `SPEC.md`. A sentence elsewhere changes only where a test holds it to the
  specification's words: the comparison page for finding 1, the templates page for finding 13.
  Whatever else the corrections leave stale is listed under *Left open*, for the review of the
  documentation.
- The text follows the tool. Where the text was silent or vague and the tool has chosen, the
  sentence written says what the tool does, tried before it was written. The only sentences that
  ask the tool to change are the three the maintainer decided: findings 3, 4 and 5. Behaviour the
  text now records and that deserves a second look is listed for the code review, and is not made a
  requirement here.
- The requirement words are those of section 1.1: **shall** binds DDD, **must** binds what is handed
  to it and names its check, and *planned* marks what is not done.
- No text of the ASAM standards enters the repository. A rule of theirs is cited by its section
  number and told in the specification's own words, and whether the specification reads the standard
  rightly is the maintainer's check.
- The gate is `python -m pytest` with coverage at 100 % of lines and branches, then `ruff check .`,
  `ruff format --check .` and `mypy`.

## Decisions

Six of the thirteen findings had two answers in the text, or none, and the tool had picked one. The
maintainer settled them on 2026-12-25, taking the answer proposed for each.

| # | Question | Decision | Changes |
| --- | --- | --- | --- |
| 2 | Does `volatile` turned on hold back a finding on the limits beside it? | No. The tool stays, and the text names the properties that hold limits back | the text |
| 3 | A `uint8` becomes a structure under the same name and `id`: one object, or one gone and others new? | One object, `changed-interface`, as `uint8` to `uint16` already is | the tool |
| 4 | Is a constant respelled `2` to `2.0` a change? | Yes, `changed-interface`: the macro and the `SYSTEM_CONSTANT` change | the tool |
| 5 | A component read alone puts one of its own inputs under a condition: an error? | No. The condition is the reader's own, and is graded as that | the tool |
| 6 | Does a calibration tool write a measurement? | No. It reads one | the text |
| 11 | Are the names a template reads part of the specification? | The templates page of the documentation is the contract, as the plugins page is a plugin's | the text |

A seventh question came out of the review of the corrections, and the maintainer answered it the
same day. A project accepts that nothing in it produces an object one of its components reads, by
relaxing `missing-producer`, and the next version of that component puts its input under a
condition. A comparison of the two versions of the project reports `narrowed-condition`, an error.
Should it be graded as the reader's own, as decision 5 grades it for a component read alone? The
answer: "Stay an error". The rule of decision 5 is for a component read alone, which is what the
text said already, so nothing changes in it or in the tool.

The reason was measured after the answer, and it is the one the maintainer gave: a project defines
its objects. Where `missing-producer` is relaxed DDD writes the definition of an object nobody
produces itself, under the condition of its first declaration (5.1), so that condition does say in
which builds the object is there. Both versions of such a project were generated, compiled and
linked: where the condition is false, the new one leaves an undefined symbol to a second reader
that states no condition, and to a writer the descriptions do not hold, which is whom such a
project relaxed the check for. The inputs of a component read alone are defined by whoever
integrates it, and that is where decision 5 stops.

## The thirteen findings

| # | Where | What the review found | What the specification says now |
| --- | --- | --- | --- |
| 1 | 4.1 | "A range that moved both ways is a widening" followed the rule for a measurement somebody reads and was limited to it by nothing. Read for calibration data, whose widening is silent, it let a range that lost one end pass in silence | the sentence has its scope: such a range is a narrowing for calibration data and for a measurement nobody reads, which is what the tool does. The comparison page follows |
| 2 | 4.1 | limits that changed are not reported beside a changed interface, and which interface was not said: `volatile` turned on is `changed-interface` and holds no limits back, and a leaf's limits are held back by a change of its variable | the properties are listed, both things are said, and so is why volatility is not one of them |
| 3 | 4.1 | no sentence decided what a variable is that passes between a plain object and a structured one | one object: the two forms share one space of names and of ids, the change is `changed-interface` at the variable, and a name the two forms state under two ids is `reused-name`. Whatever is found across the two forms is said once, at the variable, a rename is in the migration map under the variable's `id`, and what both forms state at the variable is compared. Binding, and owed by the tool |
| 4 | 3.9, 4.1 | 3.9 makes the spelling of a constant carry a type, and 4.1 compared a constant "on its value" | the value is the number and whether it is whole or fractional: `2` to `2.0` is `changed-interface` and so is `0.0` to `-0.0`, while `2.0` to `2.00` is none. Binding, and owed by the tool |
| 5 | 4.1 | with no producer in the run, the condition recorded on an input is the reader's, and was graded as if it said in which builds the object exists | where the candidate holds no producer of the object either, added is `removed-input`, replaced or dropped is `changed-condition`, and neither is `narrowed-condition`; where it holds one, the condition is the producer's and keeps its ordinary grade. Binding, and owed by the tool |
| 6 | 2, 3.3, 4 | two sentences had a calibration tool write a measurement, and `table-not-invertible` lets a measurement pass because it "is only read" | a calibration tool reads a measurement; 5.2 states that no `MEASUREMENT` carries `READ_WRITE` |
| 7 | 3.4, 3.7, 4 | the width of a bitfield was named as the bound for two of the four rules that weigh a value against the datatype | 3.7 gives the range of a field of w bits, signed and unsigned, and says it stands for the datatype's range wherever a rule weighs a value against it |
| 8 | 2 and some thirty sentences | section 2 defines a table as a curve, a map or an axis, and the `table` conversion used the bare word for something else, twice beside the first meaning | section 2 holds the term **conversion table**, and every sentence that means the conversion says so |
| 9 | 7.4 | the section said where `ddd gui` listens and not whom it answers, and called itself the place of what a project may rely on while six other sections bind `ddd gui` by name | one paragraph on the token, on what its holder can do and on what a request without it cannot; one sentence saying that what the other sections state binds as well, and naming each |
| 10 | 7.3 | seven of the eighteen findings of `ddd tool from-elf` stood in the list of severities alone, an error that turns the exit code among them | each is named at the sentence that describes its condition, and the two conditions of `elf-init-unsupported` are stated |
| 11 | 5.1 | the section named the three variables a template receives and none of what they hold, and pointed nowhere | the templates page of the documentation is the contract, and the declared structures join the data 5.1 lists as offered |
| 12 | 6, 7.3 | section 6 made every image `from-elf` refuses a usage error of `--image`, and 7.3 said in a parenthesis that `--image` reads one of them | section 6 excepts the debug-only companion, with the reason, and 7.3 says which refusals are `from-elf`'s own |
| 13 | 5.1 | `--gc-sections` was said to drop a definition no code references "with or without `-fdata-sections`", and a link of the demo to give the same result either way | as measured with `examples/cmake`, gcc 15.2.0 and GNU ld 2.46: all 22 definitions stay without `-fdata-sections`, four go with it, `used, retain` keeps all 22 and `used` alone loses the four. The templates page follows |

## The smaller points

Each sentence written says what the tool does, tried first. The kinds are the report's: two
sentences that disagreed, a silence the tool had filled, or a word to correct.

**Sections 2 and 3.**

- S1: the `ok:` line is `ddd check`'s, and `ddd list` prints none.
- S2: a leaf is a `value` member or a `bits` one. Records are counted per leaf, and `member` names a
  form and no shape.
- S3: a key written `null` where its contract allows it counts as not written, whichever key it is.
- S4: the device names Windows keeps are listed in `name-collision`, and case is ignored for them.
- S5, S6, S13: three requirement words follow section 1.1.
- S7: `limits` joins the list of interface keys.
- S8: the A2L names an enum's `COMPU_VTAB` `VTAB_<name>`.
- S9: the limits of an enum object lie within the span of its enumerators.
- S10: a conversion table takes one point at least, and a `value` member takes no `bits`.
- S11: `table-not-invertible` is asked of an object the A2L carries.
- S12: how the texts of two declarations of one enum break a tie, and which one is carried where
  `enum-conflict` is relaxed.
- S14: the two options spelled `--image` are told apart where each is defined.
- S15: the lexical form of a raster's `cycle`.

**Section 4.**

- S16: three of the nine checks held back can cause `incomplete-project`, the three whose finding
  drops a declaration.
- S17: where `local-conflict` and `enum-conflict` are reported.
- S18: of two declarations of one object in one component, the first written builds it and a later
  one counts for nothing.
- S19: where `table-not-invertible` is filed for a structured parameter and for an object the run
  holds no producer of, and what it asks of a bitfield.
- S20: the keywords refused are those of C11 and of C23.
- S21: in which order a finding names five of many paths.
- S22: an enumeration in the image agrees with the integer of its size and sign.

**Section 4.1.**

- S23: "the floor" of `ddd check --standalone` is defined where it is first used.
- S24: a file that is no delivery is refused as `schema`.
- S25: a reference compares as the object it names, not as its spelling.
- S26: `(comparison)` marks the checks that only a comparison files.
- S27: `changed-owner` covers an object that gains a producer where it had none.
- S28: a change of an instance's `export` is told at every leaf it changes.
- S29: `removed-input` loses a clause that read as a severity nobody can change.
- S30: the note on a lost `id` stays silent past eight additions that match in interface and
  storage, whatever each refers to.

**Section 5.**

- S31: a dictionary written into the output directory is recorded in the manifest as an artefact of
  its own. A later run that names no `--dictionary` leaves it, and one that names another path
  removes it. The manifest's own path is refused as the dictionary's.
- S32: a `GROUP` goes to every component one of whose declarations reaches the file, and lists the
  plain objects in declaration order, then the leaves by access path, an index as a number.
- S33: a component given as the root stands for the project wherever one is named.
- S34: the slug of a unit, and the cut of a generated name at 128 characters.
- S35: the six `COEFFS` of a linear method.
- S36: the `Inlet` example names `Inlet.ready`, and a path its type has.
- S37: the shift of a `BIT_OPERATION` replaces the one a mask implies, stated as DDD's reading.
- S38: a module fragment is written with LF line ends and without its byte order mark.
- S39: the sentence that calls the dictionary the contract says what it does not carry.
- S40: what a dictionary of format 4, 5, 7, 9 or 10 lacks, and what a comparison reads in its place.
- S41: the keys of a structure and of its members in `types`.

**Sections 6 and 7.**

- S42: what is held to the image is what the A2L states an address for.
- S43: what `ddd list` and the hover show for an initial value its conversion table does not cover.
- S44: the forms of `ddd schema`, and which of them refuses a directory.
- S45: one rule for what stdout and stderr carry, in text and with `--format json`.
- S46: `NAME` defaults to the image's name without its extension.
- S47: `BYTE_ORDER` beside `NO_A2L` is accepted and passed to no run.
- S48: it is the VS Code extension that starts the language server.

**Throughout.**

- S49: four things not done yet carry the *planned* mark of section 1.1.

## What the review of the corrections found

Nothing the tool contradicts, beyond the three rules it owes. Fourteen points in the text, each
checked against the tool before it was answered, and all of them answered: none is deferred.

**In the three rules the tool owes.**

- Finding 5 did not say which side holds no producer. Read to the letter, it made `removed-input`
  of a candidate that holds the producer under a condition, which the tool reports as
  `narrowed-condition` and rightly. The rule names the two sides now (ruling 12). A condition
  replaced lets the component read the object in a build where it did not: it may, and need not.
  The note on a lost `id` is for an input that is gone, not for one put under a condition.
- Finding 3 left three cases unsaid: a rename together with the change of form, a name reused across
  the two forms where the baseline is the structure, and what else is compared between the two.
  Each has its sentence (ruling 13).
- Finding 4: a constant respelled `0.0` to `-0.0` reaches the macro and the `SYSTEM_CONSTANT` with
  its sign, and is a change as it is for an initial value (ruling 14).

**In the other corrections.**

- S30: the note is silent past eight additions that match in interface and storage, whatever they
  refer to. The sentence had them alike in every property, which the tool does not ask.
- S45: every command says on stderr what it wrote, where the rule of the two streams named three,
  and stdout also carries the directory `ddd cmake-dir` and `ddd templates-dir` name and the address
  `ddd gui` prints.
- S40: a dictionary at format 4 or older records no raster, so an object the candidate places in
  one is `changed-storage`. The list of what older formats lack did not hold it.
- Finding 9: section 3 names `ddd gui` too, and the sections that bind it are six, not five. The
  sentence in 7.4 names each, and all that section 7 says of it.
- Finding 11: the bitfield of the generated code's example had one bit where its description in 3.7
  gives it two.
- S19: `table-not-invertible` says why it holds a bitfield with an image or without one.
- S2: records were counted per `value` member, which is wrong for a nested structure. They are
  counted per leaf.
- Finding 2: the list of what the interface is read as two lists, for want of a comma.
- Finding 8: one bare "table" of a conversion was left, in the sentence on integers of 64 bits.
- About thirty lines of one or two words, left inside paragraphs by the corrections, are rewrapped
  in a commit that changes no word.
- This record said that no image with type units could be tried. gcc 15.2.0 writes them under
  `-fdebug-types-section`, and `ddd tool from-elf` and `ddd generate a2l --image` both refuse such
  an image, with the same sentence and exit code 2: run on a DWARF 4 image and on a DWARF 5 one.

**Found while answering.** A `format` stated on the declaration of a structured object is recorded
on the instance and reaches no leaf and no record of the A2L, as its `display_identifier` does. 3.7
said so of the identifier alone, and 5.3 could be read as handing the format down to the leaves.
The text says it of both now, and that a comparison weighs neither (ruling 15).

## Rulings taken

Each is a choice this work made where neither the review nor a decision above settled it, with what
it costs if it is the wrong one.

1. **The scope.** The request was to correct the specification, so pages, docstrings and schemas
   that no test holds to its words were left as they are, and are listed under *Left open*. Cost:
   until the review of the documentation, a page may say what the specification no longer does.
2. **S49.** The `*(planned)*` at the `name-collision` entry stays in parentheses, a test holding it
   as written. Cost: one spelling of the mark that section 1.1 does not show.
3. **S18.** A later declaration under a silenced `duplicate-declaration` is not
   `incomplete-project`: the text follows the tool. The other way is to have the tool file it, as it
   does for the loader's duplicates. Cost: with the check silenced, a second declaration that
   contradicts the first vanishes behind an `ok`, and the specification now says so.
4. **S21.** The text states both orders the tool uses for the paths a finding names: an index as a
   number in `a2l-unrepresentable` and `table-not-invertible`, by code point in `address-missing`
   and `bitfield-left-out`. The other way is one order, with the tool following. Cost: two orders
   are specified, and a later unification changes the specification.
5. **Finding 5.** The decision covered a condition added. One replaced was ruled a warning,
   `changed-condition`, as one dropped already is: the component may then read the object in a build
   where it did not. Cost: if a replacement was meant to be an information too, one sentence is a
   grade too severe.
6. **S37.** The specification states, as DDD's reading of the format, that the `RIGHT_SHIFT` of a
   `BIT_OPERATION` replaces the shift a mask implies, which the A2L page already said. Cost: if the
   standard reads the other way, a tool that follows it shifts a signed field twice. That reading is
   one of the two the bitfield pull request left to the maintainer.
7. **S42.** Only what the A2L carries is held to the image: the text follows the tool. The other way
   is to compare every object the image holds. Cost: an object kept out of the A2L may be compiled
   in another size than described, and no check says so.
8. **S47.** `BYTE_ORDER` beside `NO_A2L` is accepted and passed to nothing: the text follows the
   module. The other way is to refuse it, as the module fragment is and as the command line refuses
   `--byte-order` beside `--without a2l`. Cost: the build and the command line answer one mistake in
   two ways.
9. **S31.** `NO_DICTIONARY`, like a run that names no `--dictionary`, leaves an earlier dictionary
   on the disk and in the manifest: the text follows the tool. The other way is to remove it. Cost:
   a stale dictionary can outlive the build that no longer writes one.
10. **S36.** `docs/concept.rst` keeps its `Inlet.cells[1].v`, an example that stands alone there;
    only the specification's example changed. Cost: none seen.
11. **Finding 8.** Within one item or sentence that has just named a conversion table, "the table"
    and "such a table" stand for it, and 3.4 says once that its item does so. The pages of the
    documentation, which section 2 does not bind, keep the bare word. Cost: a reader who lands in
    the middle of 3.4 reads "the table" without the term.
12. **Finding 5, its reach.** The rule holds where neither delivery holds a producer of the object.
    Where the candidate holds one - a project given as the candidate, or the component producing
    the object itself now - the condition recorded is the producer's and keeps its ordinary grade,
    which is what the tool does. Cost: if the decision was meant for every candidate, one that
    brings the producer under a condition is an error where an information was meant. The other
    half of this ruling is a ruling no more: in a project that relaxes `missing-producer` the
    condition recorded on such an object is a reader's as well, but there it is also the one DDD
    defines the object under. The rule was left stated for a component read alone, and the
    maintainer confirmed it on 2026-12-25, as *Decisions* tells. Building the rule narrowed it once
    more: a project that holds no producer defines the object too, so the candidate has to be a
    component file as well (ruling 6 of [the plan that built it](2026-12-25-compare-pairs-variables.md)).
13. **Finding 3, three cases the decision did not reach.** Whatever is found across the two forms
    is said once, at the variable, whichever form the baseline has: the general rule says a rename
    and a reused name at each leaf of a variable that has leaves, and no leaf of a structure
    answers to anything in a plain object. A rename is in the migration map once, under the
    variable's `id`. What both forms state at the variable is compared as for any variable; limits,
    an initial value and an A2L entry, which a plain object states and a structure leaves to its
    members, are not compared. Cost: a dataset keyed by the paths of the leaves finds one entry in
    the map where it has several keys, and a change of limits made together with a change of form
    is told by the change of form alone.
14. **Finding 4, the sign of zero.** `0.0` respelled `-0.0` is a change: the macro and the
    `SYSTEM_CONSTANT` carry the sign, and the specification already keeps the two apart for an
    initial value. A whole `0` respelled `-0` reaches the outputs as `0` and is none. Cost: a
    finding for a respelling that only a division or a sign test in a reader's code can tell.
15. **The `format` of a structured declaration.** It is carried on the instance, used by nothing
    and compared by nothing, as the display identifier stated there is: the text follows the tool
    and the test that holds it. The other way is to hand it down to the leaves that state none, as
    `export` is folded. Cost: a project that states a format on the declaration and expects it on
    the records gets none, and no finding says so.

## Left open

**Owed by the tool before the release.** The specification binds these three, and the tool did
otherwise when this was written. They were built the same day, in
[the pairing of the variables of two deliveries](2026-12-25-compare-pairs-variables.md):

- Finding 3: a variable that passes between a plain object and a structured one. The tool reports
  the plain object as gone and each leaf as new, calls the candidate a replacement where nobody read
  the object, and files no `reused-name` across the two forms. The three cases of ruling 13 come
  with it: the rename, the reused name, and what is compared between the two forms.
- Finding 4: a constant respelled between whole and fractional, or between `0.0` and `-0.0`. The
  tool compares the number alone and calls such a candidate a replacement.
- Finding 5: the condition of an input of a component read alone, where the candidate holds no
  producer of the object either. The tool files a condition added to such an input, and one
  replaced, as `narrowed-condition`, an error.

Each changes what a comparison reports, so each gets its entry in the changelog when it is built.
Until then no test holds the tool to these sentences, and a release cut from this branch as it is
would ship a specification the tool does not meet in these three places.

**For the code review.** Behaviour the text now records and that deserves a second look:

- S18: `-W duplicate-declaration=ignore` lets a contradicting second declaration vanish.
- S19: `table-not-invertible` is filed for an unsigned bitfield without an image, where the A2L
  carries no bitfield at all.
- S21: two orders for the paths a finding names.
- S26: `missing-producer` is filed by a comparison too, and `ddd checks` does not mark it.
- S28: one edit of an instance's `export` is one `changed-a2l` per leaf.
- S30: whether a delivery offers too many additions for the note on a lost `id` is decided on
  interface and storage, before what they refer to is weighed. One addition among nine that alone
  refers to the same axis gets no note.
- S31: a dictionary survives `NO_DICTIONARY`.
- S42: `elf-mismatch` only for what the A2L carries.
- S47: `BYTE_ORDER` beside `NO_A2L`.
- Finding 5: a component read alone as the baseline and a project that holds the producer as the
  candidate are compared on two different things, the reader's own condition and the producer's.
  A reader's `defined(C1)` against a producer under no condition is told as `changed-condition`,
  "now present in every build", though the baseline said nothing of where the object is present.
- The seventh decision: a project that tolerates a missing producer keeps `narrowed-condition`
  for a condition the first reader listed put on its input. The message is exact in that the object
  is absent where the condition is false. The reader it names is the one that put the condition
  there; what no longer links is a second reader, or a writer the descriptions do not hold, and
  whether the message should say so is a point of wording.
- Ruling 15: a `format` or a `display_identifier` stated on the declaration of a structured object
  is recorded in the dictionary and read by nothing.
- Finding 12: the two commands that refuse an image say so in one sentence and name the image in
  two ways, `ddd tool from-elf` as it was typed and `ddd generate a2l --image` by its full path.

**For the review of the documentation.** Sentences outside the specification that it no longer
agrees with, or that are less exact than it:

- Finding 6: a measurement is "an online value the software writes; a calibration tool measures it
  and may write it" in two docstrings of `src/ddd/models/objects.py`, hence in the component schema
  and the dictionary schema; the documentation of the `volatile` key, there and in
  `docs/file_formats/variable_definition.rst`, names a calibration tool among what writes a
  measurement.
- Finding 8: the pages use the bare word "table" for the conversion.
- Finding 13: the comment of `examples/templates/ddd_globals.c.jinja2`, `docs/getting_started.rst`,
  `docs/generated_artefacts.rst` and the changelog say that `--gc-sections` drops a definition no
  code references, without the condition. It holds where `-fdata-sections` is used.
- S2: "value-holding member" in `docs/consistency_checks.rst`,
  `docs/file_formats/variable_definition.rst`, the component schema and two modules.
- S36, S39: `docs/concept.rst` has the `Inlet.cells[1].v` of ruling 10, and it and
  `docs/data_dictionary.rst` call the dictionary the contract without saying what it leaves out.

**Not verified.**

- The text of the standard was not consulted, here as in the review. Every sentence that leans on it
  is taken as written, ruling 6 above all.
- The three rules the tool owes cannot be run: their sentences were reviewed by reading, and what
  the tool does today was run beside them. The sentences written after the review of the
  corrections, rulings 12 to 15 among them, were not reviewed a second time.
- The hover's reading of a value its conversion table does not cover is stated from the source,
  which shares one function with `ddd list`; the listing was run and the hover was not.
- What `ddd gui` prints when it listens on every interface was read in its source and not run;
  what a request without the token gets was run, on the loopback.
- The review's own list of what it did not exercise stands: another byte order, a packed structure,
  linkers other than GNU ld, counted layouts, string records and plugin artefacts among it.

**For the release.**

- The release is numbered 0.12.0: the specification, a message of the tool and the CMake module
  name that version for an option they remove.
- 0.11.0 wrote dictionaries of format 9. This release writes format 11, and no release wrote 10.
- What earlier plans left open and the review named as bearing on the release is unchanged: a
  numeric default of a conversion table in a file stamped `1 61`, an `IF_DATA XCP` block without an
  `A2ML`, the values the loader reads and the schema refuses, and the two readings of the standard
  on a bitfield.

## Progress log

- 2026-12-24 and 25: the review. Nothing in the repository changed.
- 2026-12-25: the maintainer settles the six decisions and asks for the corrections. Baseline on
  the untouched branch: `15104 passed`, coverage 100 %.
- 2026-12-25: the corrections, one commit per finding and one per section for the smaller points:
  findings 6 and 7, sections 2 and 3, section 4, findings 1 to 5, section 4.1, findings 13 and 11,
  section 5, findings 12, 10 and 9, sections 6 and 7, finding 8, and a rewrap of seventeen lines.
  The eleven test files that read `SPEC.md` pass after each: `7515 passed`. Where a test holds a
  sentence that changed, it follows in the same commit: 24 places of `tests/test_documentation.py`.
- 2026-12-25: tried while correcting, beyond what the review ran: eight builds of `examples/cmake`
  for finding 13; a scratch copy of the same example for `NAME`, `NO_DICTIONARY` and `BYTE_ORDER`;
  images the reader refuses and the debug-only companion, for finding 12; `ddd gui` on the
  loopback, for finding 9. The review had `NAME` and `BYTE_ORDER` as read in the module and not
  run, and counted finding 13 from a link by hand: all three are now confirmed by a build.
- 2026-12-25: the gate on the corrected branch, before its review: `15104 passed`, coverage 100 %
  of lines and of branches, `ruff check .`, `ruff format --check .` and `mypy` clean, and the
  documentation built by Sphinx's `dummy` builder under `-W` without a warning. That builder
  renders no diagram.
- 2026-12-25: the review of the corrections, by one independent reader, and its answers in three
  commits: a rewrap that changes no word, the three rules the tool owes, and the other corrections
  with the one test string they change. `7515 passed` after each.
- 2026-12-25: tried while answering: an input's condition added, replaced and dropped with a
  component read alone on both sides, and its two cases with a project as the candidate; a constant
  respelled four ways, with the macro and the `SYSTEM_CONSTANT` each gives; a baseline of format 4
  against a candidate that states a raster; the stream on which each command says what it wrote; a
  `format` on a structured declaration, in the dictionary, in the A2L and in a comparison; two
  images with type units, through both commands that read an image.
- 2026-12-25: the gate again, on the branch with those answers, at `c9891d1a`: `15104 passed`,
  coverage 100 % of lines and of branches, `ruff check .`, `ruff format --check .` and `mypy`
  clean, and the `dummy` build of the documentation without a warning. Only this record changed
  after that run, and no test reads it.
- 2026-12-25: pushed at the maintainer's word, as pull request #110. The maintainer answers the
  question the review of the corrections had left open: a project that tolerates a missing
  producer keeps its error.
- 2026-12-25: the maintainer gives the reason, a project defines its objects and a module cannot
  check what is defined outside it, and asks whether the two are held apart so. They are. The
  generated C of the project that tolerates a missing producer shows DDD defining the object under
  the reader's condition, and a link failing where it is false. The recommendation to lift that
  error was wrong, and so was a note for the code review that called its message wrong; both are
  withdrawn here.
