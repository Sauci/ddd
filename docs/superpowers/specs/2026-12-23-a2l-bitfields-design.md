# Bitfield members in the a2l: a `BIT_MASK` out of the linked image

- **Status:** [the index](../README.md) says whether this was carried out, and when
- **Agreed:** with the maintainer on 2026-12-23: the behaviour of sections 3 and 6, the decision of
  section 5, and the approach of section 2 with the word of section 4. What is marked *this
  design's call* was settled in writing it. It answers
  [#98](https://github.com/Sauci/ddd/issues/98), "add BIT_MASK support in generated A2L file".

## 1. Goal

A structure member may be a `bits` member, a C bitfield (`src/ddd/models/types.py`). Today the a2l
carries none of them:

- `_carries` in `src/ddd/backends/a2l/model.py` leaves every bitfield out, and every selection of
  the file goes through it: the records, the symbols an image or a map is asked about, the
  conditional objects, the groups.
- Its docstring says the analysis reports this once per object. No check does:
  `tests/test_a2l_names.py` pins zero findings for a bitfield, so it leaves the file in silence.
- SPEC.md section 5.2 marks carrying a bitfield as planned, waiting "for a build to report both the
  word and the bits". The `--image` design of 2026-10-02 left it open in its section 9: the address
  of the field's storage unit and a `BIT_MASK`, for `--image` only, since a map cannot say where
  bits are.

After this design, a run given `--image` writes every bitfield the format can describe as a record
at the word that holds it, with a `BIT_MASK`, and with a `BIT_OPERATION` where the field is signed.
What the run cannot place, and what the format cannot describe, stays out, and a finding says so.

### Not in this design

- **Bitfields in a run without an image.** A map, or no address source, still leaves them out;
  section 2 says why, and section 6 the finding that now says so.
- **Signed bitfields of a parameter-kind structure,** which no version of the format can describe
  (section 5).
- **Predicting where a field's bits are.** DDD reads them back from the build, as
  `src/ddd/models/types.py` holds for every member's offset.
- Selectable a2l versions, and 1.7's own keywords: DDD keeps writing 1.6.1.

## 2. Approaches

Three were laid out; the maintainer chose the first on 2026-12-23.

1. **The image places each field (chosen).** The placement `--image` already runs
   (`src/ddd/addresses.py`) stops refusing a bitfield step. It finds the word that holds the field
   (section 4) and its offset, as it does for any member, and works out the mask from the field's
   bit position, its width and the image's byte order. The backend writes the mask, and a
   `BIT_OPERATION` for a signed field of a measurement. A run without an image never asks about a
   bitfield, so a map run does not report one missing.
2. **Predict the layout from the description.** `ddd tool from-elf` already holds the System V
   and AAPCS rules for its layout warnings (`src/ddd/toolbox/mapping.py`, `_natural`), so every run
   could write masks, even one with no address source. Rejected: it breaks the rule that DDD reads
   bit positions back from the build; the rules give up on a machine the toolbox holds no table
   for; and a packed structure, or a project's own template, gets a wrong mask that looks right.
3. **Let the address map carry a bit position.** Map runs would carry bitfields too. Rejected: it
   changes a public file format, and `nm` prints no bit position, so whoever writes the map needs a
   DWARF reader, which is what `--image` already is.

The first is what the `--image` design left open, and the only one where every mask comes from the
build that runs.

## 3. What the a2l carries

**The format.** The citations are of ASAM MCD-2 MC 1.7.1 and of ASAP2 1.51, read on 2026-12-23;
the 1.6.1 text, the version DDD writes, was not to hand.

- `BIT_MASK` is allowed in `MEASUREMENT` and in `CHARACTERISTIC` (1.7.1 4.7.29, 4.7.99 and 4.7.37,
  1.51 6.3.21). A tool masks the value it reads, then shifts it right by the position of the mask's
  lowest set bit, so a field reads as its own number. The limits are those of that number: ASAM's
  1.7.1 demo file gives a `UWORD` masked `0x0FF0` the limits `0 255`, which is what DDD already
  derives from a field's width (`bitfield_range`).
- `BIT_OPERATION` is allowed in `MEASUREMENT` alone (1.7.1 4.7.30 and 4.7.99, 1.51 6.3.22 and
  6.3.86). Where it is present its own shift replaces the mask's; after the shift, `SIGN_EXTEND`
  copies the field's top bit to every bit on its left.
- The mask is a four byte `long` in 1.51 and a `uint64` in 1.7.1. Chapter 2.1 of 1.7.1, which lists
  what changed incompatibly since 1.6, does not name it.

**What each bitfield becomes:**

| The member | In a run given `--image` | In any other run |
| --- | --- | --- |
| unsigned, of a measurement or a parameter | its record, with a `BIT_MASK` | left out, `bitfield-left-out` |
| signed, of a measurement | its record, with a `BIT_MASK` and a `BIT_OPERATION` | left out, `bitfield-left-out` |
| signed, of a parameter | left out, `a2l-unrepresentable` (section 5) | the same |
| not placed by the image | left out, `address-missing` (section 6) | - |

A member kept out by its `a2l` block, or by its variable's, stays out as today, and nothing new is
said about it.

**The record** of a bitfield is a member's record, as SPEC.md section 5.2 describes one, with these
differences:

- It is a `MEASUREMENT` for a measurement-kind variable and a `CHARACTERISTIC` of type `VALUE` for a
  parameter-kind one. A bitfield is never an array, so there is no `VAL_BLK`.
- Its datatype is the member's `datatype`, as the backend spells it: `sint8` is `SBYTE`, `uint16`
  is `UWORD`.
- `ECU_ADDRESS` is the address of the word that holds the field (section 4), and `SYMBOL_LINK`
  names the variable's symbol and the word's offset from it in bytes.
- `BIT_MASK` is the field's bits in that word, read as an integer of the record's datatype in the
  image's byte order. It is written in upper case hexadecimal, as `ECU_ADDRESS` is, with two digits
  for every byte of the word: `0x1E` for a `UBYTE`, `0x01FF` for a `UWORD`, `0x000000FFFFFFFFFF`
  for an `A_UINT64`. *This design's call:* a mask is written as wide as its word, up to 64 bits, as
  a2ltool writes one. 1.7.1 states a 64-bit mask; the 1.6.1 file DDD writes already holds 64-bit
  datatypes (`A_UINT64`, `A_INT64`), of which 1.51 has none; and the 1.6.1 text could not be
  checked.
- A signed field of a measurement adds a `BIT_OPERATION` stating `RIGHT_SHIFT` by the position of
  the mask's lowest set bit, written even where it is 0, and `SIGN_EXTEND`.
- `BIT_MASK`, then `BIT_OPERATION`, follow `SYMBOL_LINK` (*this design's call*; the format sets no
  order).
- Everything else is any member's: the conversion and its method, the limits, `FORMAT`,
  `DISPLAY_IDENTIFIER`, the raster's `IF_DATA XCP`, the condition comment, the component's `GROUP`.
  An enum conversion of a bitfield gets its `COMPU_VTAB` once the record reaches the file, which
  SPEC.md section 5.2 says no bitfield's does today.

`Status.trim` of the address fixtures, a `sint8 : 4` of a measurement, which the x86_64 image
holds at bits 1 to 4 of the variable's first byte. The record is written as today's
`Status.level` is beside it, and the two keywords are new:

```
    /begin MEASUREMENT Status.trim "Four signed bits after it"
      SBYTE NO_COMPU_METHOD 0 0 -8 7
      ECU_ADDRESS 0x00004030
      SYMBOL_LINK "Status" 0
      BIT_MASK 0x1E
      /begin BIT_OPERATION
        RIGHT_SHIFT 1
        SIGN_EXTEND
      /end BIT_OPERATION
    /end MEASUREMENT
```

On the big endian images the same field is `BIT_MASK 0x78` with `RIGHT_SHIFT 3`.

## 4. The word that holds a field

The image says where a field's bits are: `ddd.elf` reads each member's bit offset, from either
form DWARF writes it in, as the bits from the start of its structure, counted from the first
byte's least significant bit on a little endian target and from its most significant bit on a big
endian one, and the member's width. The walk of a path adds the bytes of every step before it, so
the field's bits are known from the start of its variable: bit `b`, width `w`.

- **The word** is `S` bytes, `S` being the size of the record's datatype, the description's. Of
  the windows of `S` bytes that start at a byte `k` of the variable, hold bits `b` to `b + w - 1`,
  and end inside the variable, it is the most aligned one: the one whose `k` is a multiple of the
  greatest power of two, `S` at most (`k = 0` counts as a multiple of `S`). The windows that qualify
  are consecutive and `S` at most, so exactly one is the most aligned.
- That is the storage unit a System V or an AAPCS compiler gives the field, a window aligned to its
  own size, and it is still right where a target aligns a type below its size, as i386 aligns a
  `uint64_t` to 4: the fixtures' `Mixed.big` (`uint64 : 40`) sits at bits 32 to 71 on i686, in the
  eight bytes from byte 4. A rule aligning the word to its own size, which is how a2ltool reads a
  DWARF 4 offset, takes bytes 0 to 7 there and drops 8 of the 40 bits. Tried on 2026-12-23 on the
  34 bitfields of the fixture project on all five images, 170 in all: every one has a word, and
  none of the words reaches past its structure.
- *This design's call:* the word ends inside the variable. A tool reads a record's whole word, and
  writes a characteristic's whole word back, so a word past the variable's end would read, and
  write, whatever the image keeps after it. Without the bound, the most aligned window can do so on
  such a target, where a field ends a structure.
- **The mask** is `(2^w - 1) << shift`, the shift being `b - 8k` on a little endian image and
  `8S - w - (b - 8k)` on a big endian one.
- **No window holds it,** as a packed structure can make a field cross every one, or a variable
  smaller than the field's datatype leave no room for one, or a description state a narrower
  datatype than the image's field: the field is not placed, and its reason says that no word of its
  datatype inside the variable holds its bits.
- **The mask is the image's,** its position and its width: where the bits are is the build's to say.
  The description's width gives the limits. Where the two widths differ, `elf-mismatch` says so
  (section 6), as it does of a member's size.
- **A leaf is placed only as what its description says it is:** a step that reaches a bitfield where
  the description states a value member, or a member where it states a bitfield, is not placed, and
  the reason says which of the two the image holds. Today's reason, that an address cannot describe
  a bitfield, is retired.

## 5. Signed bitfields of a parameter

The maintainer's decision, 2026-12-23: a signed bitfield of a parameter-kind structure is kept out
of the a2l, and a finding says why.

- **Why it cannot be described.** A `CHARACTERISTIC` has no `BIT_OPERATION`, in 1.51 as in 1.7.1,
  so nothing in the file can say that the field is to be sign extended. A tool that follows the
  text reads a -3 in a `sint8 : 4` as 13, past the limits the record states. a2ltool writes such a
  field anyway, with a signed datatype, and leaves the sign to the tool; DDD's a2l states nothing
  the format cannot.
- **The finding** is `a2l-unrepresentable`, a warning, filed by `ddd check`, so the editor and the
  GUI show it too. One per parameter-kind variable and member, at the variable's definition, naming
  the record and why. Were the fixtures' `Tuning_t` to hold a `sint8 : 3` named `bias`:

  ```
  engine.ddd.json#component.interface[16].definition: warning[a2l-unrepresentable]: 'Tuning.bias' is a signed bitfield of a parameter, and a CHARACTERISTIC cannot sign-extend it, so the a2l leaves it out
  ```

  *This design's call:* the finding is one per variable and member declaration, however many
  records the member gives the variable: an array of structures, or a structure reached twice,
  lists its records, five by name and the rest counted, as `address-missing` lists names:
  `'Tunings[0].bias', 'Tunings[1].bias' and 1 other are signed bitfields of a parameter, ...,
  so the a2l leaves them out`.
- It is kept out of every run, image or not, and the a2l checks of section 6 skip it, as they skip
  what the file never carries. A measurement of the same structure carries the field.

## 6. Findings, and what each tool shows

**`ddd check`,** and with it the language server and `ddd gui`, which show its findings:

- `a2l-keyword`, and the length causes of `a2l-unrepresentable`, start holding every bitfield that
  can reach the file: all but section 5's. A bitfield called `MAP` becomes an error, and a
  description of 300 characters a warning, as for a value member. The tests that pin no finding
  for a bitfield (`TestWhatTheA2lDoesNotCarryIsNotHeld` in `tests/test_a2l_names.py` and its
  neighbours) are turned round.
- The cause of section 5 joins `a2l-unrepresentable`.

**`ddd generate`,** in a run that writes the a2l:

- **With `--image`,** a bitfield the image does not place is left out of the file, rather than
  written at address 0 as a value is, since a record without its mask would claim the whole word.
  It is `address-missing` all the same, in a finding of its own beside the one for values, its
  reasons as notes, as `_check_image_coverage` in `src/ddd/cli.py` writes them today. Its last
  words are `they are left out of the a2l`, where the values' finding ends `they reach the a2l at
  address 0`.
- **With `--image`,** `elf-mismatch` holds a placed bitfield to its description as it holds any
  member, on its size and its encoding, and also on its width, in the wording it gives a size:
  `'Status.trim' is not held by the image as its description states: as its width, the
  description states 4 bits and the image holds 5 bits`.
  - *This design's call:* a `_Bool` bitfield of the image agrees with a `uint8` bitfield of the
    description. `ddd tool from-elf` describes one as the other (`elf-boolean-bitfield`, since
    DDD refuses a boolean bitfield), so a project that keeps its own C would otherwise meet a
    warning its description cannot clear, and a `--strict` build would stop on it. It is the
    reverse of the agreement `src/ddd/agreement.py` already makes for a `boolean` description over
    an unsigned byte.
  - *This design's call:* the note that follows a bitfield's difference says what the record
    then does. The mask is the image's, so a calibration tool reads the bits the image holds
    whatever the size or the width the description states; what a size or a width puts wrong is
    the limits, which come from the description. A difference in encoding is the one that misreads
    the field, since only the description decides whether it is sign extended. Today's note, that
    a tool reads the variable as the image does not hold it, stays for a value member and for a
    bitfield's encoding.
- **Without `--image`,** with a map or with no address source, `bitfield-left-out`, a new check at
  `info`, says once per run which bitfields the file leaves out, five by name in the file's sorted
  order and the rest counted, as `address-missing` names its symbols (the fixture project's):

  ```
  <project>: info[bitfield-left-out]: the a2l leaves out 'Cells[0].bias', 'Cells[0].valid', 'Cells[1].bias', 'Cells[1].valid', 'Cells[2].bias' and 29 others: only --image says where a bitfield's bits are
  ```

  It counts only what the file would carry with an image: no section 5 member, nothing kept out by
  its `a2l` block, nothing a condition left out.

**`ddd compare`:** no change. A bitfield's width and datatype are interface already
(`src/ddd/compare.py`), and `changed-a2l` compares its `a2l` block as any member's. Where its bits
are is the build's to say, which no delivery carries.

**The language server and `ddd gui`:** no change beyond the findings. The hover keeps spelling
`uint16:2`, and a type's Members table keeps its Holds and Bits columns.

**The dictionary:** no change; `ddd dump` stays at format 10, since a bit position is not in it.

## 7. Where the code lives

- **`src/ddd/addresses.py`** places a bitfield step (section 4). It is told which symbols the a2l
  states as bitfields and the size of each one's datatype, and gives back each one's word address
  and offset, as for any symbol, and its mask (`Placed.masks`, beside `Placed.links`). *This
  design's call:* the placement works out the word and the mask, since both are the image's layout
  and its byte order, and the backend only spells them; whether `Held` carries the bit position
  beside them is the builder's. The variable that bounds the word is the type the walk goes
  through, the one it already takes where the image describes a variable two ways (`Held.apart`).
- **`src/ddd/backends/a2l/model.py`** asks two questions of a bitfield where it asks one of a value
  member, at two moments of the run. Before the placement, which bitfields an image is asked about:
  in a run with an image, every one that can reach the file, all but section 5's, and in any other
  run none, so that a map never reports one missing. After it, which ones the file carries: those
  the run's options hold a mask for. Every selection that goes through `_carries` today (the
  records, the conditional objects, the groups) takes the second. `A2lOptions` gains the masks,
  and the views their `BIT_MASK` and `BIT_OPERATION`.
- **`templates/project.a2l.jinja`** writes the two keywords.
- **`src/ddd/analysis.py`:** the a2l checks hold bitfields (section 6), and section 5's cause.
- **`src/ddd/agreement.py`:** the width, the `_Bool` bitfield, and the note after a bitfield's
  difference (section 6).
- **`src/ddd/cli.py`:** hands the bitfields to the placement, files `bitfield-left-out`, and words
  `address-missing` for a bitfield left out.
- **`src/ddd/diagnostics.py`** registers `bitfield-left-out`, at `info`.
- The docstrings that say a bitfield reaches no a2l: `_carries` and `addressed_symbols`,
  `ResolvedLeaf.bits` in `src/ddd/ir.py`, `_walk` in `src/ddd/addresses.py`.

## 8. Testing

**Unit tests,** one per rule:

- the word and the mask, on little and big endian, for each datatype size, a field at bit 0 and at
  the top of its word, the i386 window aligned to 4, a most aligned window that would end past the
  variable, a field no window holds, and masks past 32 bits;
- the placement over images built by hand, as `tests/test_addresses.py` builds them: a bitfield
  step placed, the reasons of section 4, a value member and a bitfield each reached as the other;
- the records: an unsigned measurement and characteristic, a signed measurement, with a shift of 0
  and of more, a signed parameter left out, an enum bitfield's `COMPU_VTAB`, the `GROUP`, a run
  without masks leaving every bitfield out;
- the findings: section 5's, once per variable and member and not for a measurement, an exported
  `false` member or an element; the a2l checks now holding a bitfield; `bitfield-left-out` in a map
  run and a run with no address source and never with an image; `address-missing` for a bitfield
  left out; `elf-mismatch` on the width, on a bitfield's size and encoding with its note, and none
  for a `_Bool` bitfield described as a `uint8` one.

**Real images.** The address fixtures (`tests/fixtures/addresses/`, built in Docker by
`docker/build_address_fixtures.py` and committed) already hold 34 bitfield leaves of several widths,
signed and unsigned, in words of one to eight bytes, on five rows: little and big endian, 32 and
64 bit, gcc and clang, i686 among them. They gain a mask oracle that is the toolchain, never DDD's
reader: for each bitfield, a constant of its variable's type with that one field set to all ones
(a designated initializer, `{ [1].valid = 1 }` for `Cells[1].valid`), compiled into the image, its
bytes read back with binutils as the offsets are. For every row and every bitfield,
`ddd generate a2l --image` must write a record whose word and mask select exactly the bits the
compiler set, and a `BIT_OPERATION` for every signed field of a measurement. The offsets oracle
keeps to the value members, since `offsetof` cannot name a bitfield. The fixture project's
parameter, `Tuning`, holds no signed bitfield; the builder may add one, so that a real image shows
it left out. `test_no_bitfield_member_has_an_address` and its neighbours are turned round. Every
row writes a mask past 32 bits from the start: `Mixed.big` on all five (`0x000000FFFFFFFFFF` on
the little endian ones, `0xFFFFFFFFFF000000` on the big endian ones), and `Mixed.small` on x86_64
and armv7m (`0x00007F0000000000`).

The project's usual gates apply: 100 % line and branch coverage, ruff, format and mypy clean, every
message asserted whole, and the whole suite run with `python -m pytest`.

## 9. Documentation

- **SPEC.md:** section 5.2's paragraph on structured objects, its sentence that a `bits` member
  reaches no a2l, and its note on the `COMPU_VTAB` of a bitfield's enum; section 6's reason that a
  step names a bitfield; section 4's `a2l-unrepresentable`, which is no longer always "written
  whole", its `elf-mismatch`, which holds a bitfield's width and lets a `_Bool` bitfield agree with
  a `uint8` one, and the new `bitfield-left-out`.
- **`docs/a2l.rst`:** "What is emitted for what", which says a `bits` member produces no record, and
  a part on bitfields with the record of section 3.
- **`docs/consistency_checks.rst`** gets `bitfield-left-out` and section 5's cause;
  **`docs/file_formats/types.rst`**, that a bitfield reaches the a2l with `--image`;
  **`docs/build_integration.rst`**, that the image route is the one that carries bitfields;
  **`docs/toolbox.rst`**, that the `uint8` description it writes of a `_Bool` bitfield agrees with
  the image.
- **The CHANGELOG's Unreleased section** gets the records, the new check, and the stricter
  `ddd check`, which a project with a bitfield named like an ASAP2 keyword meets.

## 10. At a glance

| Case | Result |
| --- | --- |
| unsigned bitfield, `--image` | its record at its word, with a `BIT_MASK` |
| signed bitfield of a measurement, `--image` | the same, with `BIT_OPERATION`: `RIGHT_SHIFT`, `SIGN_EXTEND` |
| signed bitfield of a parameter | left out; `a2l-unrepresentable`, a warning, from `ddd check` |
| bitfield, run without `--image` | left out; `bitfield-left-out`, info, once per run |
| bitfield the image does not place | left out; `address-missing`, its reason as a note |
| image and description disagree on the width | `elf-mismatch`; the image's bits, the description's limits |
| a `_Bool` bitfield of the image, described as `uint8` | agrees, as `ddd tool from-elf` describes it |
| bitfield named like an ASAP2 keyword | `a2l-keyword`, an error, from `ddd check` |

## 11. Left open

- **Signed bitfields of a parameter,** should a version of the format, or the calibration tool a
  project uses, say how a masked characteristic is sign extended.
- **Bitfields in a run without an image,** which a map with bit positions could carry (section 2).
- **Masks past 32 bits in a 1.6.1 file,** written as 1.7.1 states them; a 1.6.1 reader that refuses
  one would be the first to say otherwise. The fixtures hold such masks on every row, so the
  question is met from the first build, not only in a rare project.
- **Boolean bitfields in a description,** which DDD refuses (`elf-boolean-bitfield`); this design
  only keeps the image check from flagging the `uint8` description `ddd tool from-elf` writes for
  one.
