import { describe, expect, test } from "vitest";
import type { PlanReply, RasterUse, SharedEntry, SharedReply } from "../api/types";
import { planEdit } from "./plans";
import {
  addedValueRefusal,
  addFormRefusal,
  addTitle,
  constantAdd,
  constantDescription,
  constantValue,
  declaredInComponent,
  isDeclared,
  kindNamed,
  opensPanel,
  rasterAdd,
  rasterRaw,
  rasterRemovable,
  rasterRemoveBlocked,
  rasterSet,
  rasterUseRoute,
  rasterUseWhat,
  requestOf,
  rowKey,
  SECTION_ACCESSES,
  SHARED_KINDS,
  SHARED_VOCABULARIES,
  type SharedSelection,
  sectionAdd,
  sectionRaw,
  sectionRemoveBlocked,
  sectionSet,
  selectionAt,
  tabTitle,
  vocabularyOf,
} from "./shared";

const reply = (names: string[]): SharedReply => ({
  revision: 1,
  entries: names.map((name) => ({
    kind: "constant",
    name,
    states: "16",
    uses: 0,
    findings: 0,
  })),
});

const PUMP_FILE = "C:/w/pump.ddd.json";

/** One shape naming a raster, of whichever of the two kinds `RasterUse.kind` spells: the pointer
 * is the one the kind implies, so a use built here is one the server could really answer. */
const use = (kind: RasterUse["kind"], name: string, component: string | null): RasterUse => ({
  path: PUMP_FILE,
  pointer: kind === "component" ? "component.raster" : "component.interface[0].definition.raster",
  kind,
  name,
  component,
});

/** A constant and a section both called FOO - a table of the one shape a row keyed by name alone
 * could not tell apart. `SECTION_NAME_PATTERN` is `[A-Za-z0-9_.$]+`, so a section called FOO is a
 * name the loader takes, and the kind is then the only thing between the two rows. */
const ONE_SPELLING: SharedReply = {
  revision: 1,
  entries: [
    { kind: "constant", name: "FOO", states: "4", uses: 0, findings: 0 },
    { kind: "section", name: "FOO", states: "read-write, align 4", uses: 0, findings: 0 },
  ],
};

/** A `SharedEntry` per kind word, named `N0`, `N1`, ... so a row is never mistaken for another of
 * the same kind - `tabTitle` counts by `kind` alone, and the name only has to keep entries apart. */
function entries(kinds: string[]): SharedEntry[] {
  return kinds.map((kind, index) => ({
    kind,
    name: `N${index}`,
    states: "x",
    uses: 0,
    findings: 0,
  }));
}

describe("the tab's summary line", () => {
  test("names each vocabulary that has entries", () => {
    expect(tabTitle(entries(["constant", "constant", "section"]))).toBe("2 constants · 1 section");
  });

  test("counts a third vocabulary exactly as the first two - it does not know their words", () => {
    // A `for (const kind of ["constant", "section"])` fixed to the two vocabularies of the day
    // would pass every other test in this file without ever consulting a third word. This case was
    // written while `raster` was not yet one the tab held, and it passed then for the reason it
    // passes now: `tabTitle` does not know any vocabulary's word, and counts whichever kinds
    // `entries` actually carries - which is what made the third vocabulary a data change, and what
    // would make a fourth one.
    expect(tabTitle(entries(["constant", "raster", "raster", "section"]))).toBe(
      "1 constant · 2 rasters · 1 section",
    );
  });

  test("says one of a kind in the singular", () => {
    // Part 13 shipped a plural no assertion could tell from the wrong one, because "1 shape" is a
    // substring of "1 shapes". `toBe` on the whole line is what catches a mutation that always
    // pluralises.
    expect(tabTitle(entries(["constant"]))).toBe("1 constant");
  });

  test("names only the kinds that have any", () => {
    expect(tabTitle(entries(["section", "section"]))).toBe("2 sections");
  });

  test("says a project with none declares none", () => {
    expect(tabTitle([])).toBe("This project declares nothing in its shared files.");
  });
});

describe("whether a name is declared", () => {
  test("a name the table holds is declared", () => {
    expect(isDeclared(reply(["TREND_SAMPLES"]), "constant", "TREND_SAMPLES")).toBe(true);
  });

  test("a name it does not hold is not - which is what opens the add form", () => {
    expect(isDeclared(reply(["TREND_SAMPLES"]), "constant", "CELLS")).toBe(false);
  });

  test("a name of another kind is not, however it is spelled", () => {
    expect(isDeclared(reply(["TREND_SAMPLES"]), "section", "TREND_SAMPLES")).toBe(false);
  });
});

describe("whether the tab draws an entry's panel or the form declaring it", () => {
  const trend: SharedSelection = { kind: "constant", name: "TREND_SAMPLES" };

  test("an entry the table lists opens its panel", () => {
    expect(opensPanel(reply(["TREND_SAMPLES"]), trend, null)).toBe(true);
  });

  test("an entry it does not list opens the form, where the tab holds no panel of it", () => {
    expect(opensPanel(reply(["PRESSURE_CELLS"]), trend, null)).toBe(false);
  });

  test("the panel the tab holds stays while the table no longer lists its entry", () => {
    // Its file saved half-written, the entry gone, or the entry renamed into a moment ago: the
    // panel's own answer says which, where the form would offer to declare it again.
    expect(opensPanel(reply([]), trend, rowKey("constant", "TREND_SAMPLES"))).toBe(true);
  });

  test("holding another entry's panel holds none for this one", () => {
    expect(opensPanel(reply([]), trend, rowKey("constant", "PRESSURE_CELLS"))).toBe(false);
  });

  test("nor does holding the panel of another vocabulary's entry spelled the same", () => {
    expect(opensPanel(reply([]), trend, rowKey("section", "TREND_SAMPLES"))).toBe(false);
  });
});

describe("which vocabularies the tab holds", () => {
  test("offers all three, constants first - the order the server walks and sorts them in", () => {
    expect(SHARED_VOCABULARIES).toEqual(["constant", "section", "raster"]);
  });

  test("names each by its plural, which is also its file's own word", () => {
    expect(SHARED_VOCABULARIES.map(vocabularyOf)).toEqual(SHARED_KINDS);
  });

  test("pluralises a kind the page has no route for just the same", () => {
    // A hypothetical fourth vocabulary's row, were the table ever to list one before route.ts
    // knew about it, still has to read as something in its column.
    expect(vocabularyOf("widget")).toBe("widgets");
  });

  test("a word settles on the vocabulary it names", () => {
    expect(kindNamed("sections")).toBe("section");
    expect(kindNamed("constants")).toBe("constant");
    expect(kindNamed("rasters")).toBe("raster");
  });

  test("a word naming none of them settles on nothing, rather than on the first", () => {
    // The chooser takes any text typed. "section" is the singular, which no vocabulary is known
    // by here, and "widgets" is a vocabulary the tab does not hold at all: both leave the chooser
    // unset rather than guessing.
    expect(kindNamed("section")).toBeUndefined();
    expect(kindNamed("widgets")).toBeUndefined();
    expect(kindNamed("")).toBeUndefined();
  });
});

describe("a section's own two accesses", () => {
  test("are the model's, read-write first", () => {
    expect(SECTION_ACCESSES).toEqual(["read-write", "read-only"]);
  });
});

describe("what the add form is called", () => {
  test("names the vocabulary the chooser is on", () => {
    expect(addTitle("constant")).toBe("Declare a constant");
    expect(addTitle("section")).toBe("Declare a section");
  });

  test("names none while the chooser is unset", () => {
    expect(addTitle(undefined)).toBe("Declare an entry");
  });
});

describe("the key a row is selected by", () => {
  test("carries the row back whole, whichever vocabulary it belongs to", () => {
    expect(selectionAt(rowKey("section", ".calib"))).toEqual({ kind: "section", name: ".calib" });
    expect(selectionAt(rowKey("constant", "TREND_SAMPLES"))).toEqual({
      kind: "constant",
      name: "TREND_SAMPLES",
    });
    expect(selectionAt(rowKey("raster", "10ms"))).toEqual({ kind: "raster", name: "10ms" });
  });

  test("tells two rows of one spelling apart", () => {
    // The collision this key exists for. Both rows of ONE_SPELLING are declared, each under its
    // own kind, and a key of the name alone would have given them one id - `shared_rows` sorts by
    // kind then name, so the constant's row would always have answered for both.
    expect(isDeclared(ONE_SPELLING, "constant", "FOO")).toBe(true);
    expect(isDeclared(ONE_SPELLING, "section", "FOO")).toBe(true);
    expect(rowKey("constant", "FOO")).not.toBe(rowKey("section", "FOO"));
    expect(selectionAt(rowKey("section", "FOO"))).toEqual({ kind: "section", name: "FOO" });
    expect(selectionAt(rowKey("constant", "FOO"))).toEqual({ kind: "constant", name: "FOO" });
  });

  test("a row of a kind no address can name comes back as no selection", () => {
    // A vocabulary the tab does not hold at all - a fourth one, were it to exist - leaves the
    // address bare rather than opening another vocabulary's.
    expect(selectionAt(rowKey("widget", "10ms"))).toBeUndefined();
  });

  test("a key with no vocabulary in it is no selection either", () => {
    expect(selectionAt("FOO")).toBeUndefined();
  });

  test("splits at the first space, so a name holding one would still come back whole", () => {
    expect(selectionAt("section .a b")).toEqual({ kind: "section", name: ".a b" });
  });
});

describe("the json text a section's key travels as", () => {
  test("a string key goes in its quotes", () => {
    expect(sectionRaw("access", "read-only")).toEqual({ raw: '"read-only"' });
    expect(sectionRaw("description", "calibration flash")).toEqual({ raw: '"calibration flash"' });
  });

  test("alignment goes without them - quoted, it is a string the file's loader refuses", () => {
    expect(sectionRaw("alignment", "8")).toEqual({ raw: "8" });
  });

  test("alignment is read as every field reads a number (fix round 1, I1)", () => {
    // It travelled as raw json, so `0x10` reached the server to be refused in the json parser's
    // words. What the number must be beyond the grammar - whole, a power of two - is the
    // server's to say, as it is a dimension's.
    expect(sectionRaw("alignment", "0x10")).toEqual({
      refusal: "'0x10' is not a number in decimal notation",
    });
    expect(sectionRaw("alignment", "eight")).toEqual({ refusal: "'eight' is not a number" });
    expect(sectionRaw("alignment", "1,000")).toEqual({
      refusal: "the comma in '1,000' could be a decimal point or a thousands separator",
    });
    expect(sectionRaw("alignment", "1,5")).toEqual({ raw: "1.5" });
    expect(sectionRaw("alignment", " 8 ")).toEqual({ raw: "8" });
    expect(sectionSet(".calib", "alignment", "0x8")).toEqual({
      refusal: "'0x8' is not a number in decimal notation",
    });
  });

  test("a set the page refuses is no request, and one it reads is the request", () => {
    expect(requestOf(sectionSet(".calib", "alignment", "0x8"))).toBeNull();
    expect(requestOf(rasterSet("10ms", "event", "x"))).toBeNull();
    expect(requestOf(sectionSet(".calib", "alignment", "8"))).toEqual({
      action: "set",
      name: ".calib",
      key: "alignment",
      raw: "8",
    });
  });

  test("a set request quotes by the very key it carries", () => {
    // What the panel's own `satisfies` clause cannot say: that the key reaching the request is the
    // key that decided the quoting. Spelled twice, the two could be spelled differently - measured
    // in fix round 1, `sectionRaw("access", draftAlignment)` under the alignment request passed
    // every gate this repo has and sent `?raw="8"` for an alignment.
    expect(sectionSet(".calib", "alignment", "8")).toEqual({
      action: "set",
      name: ".calib",
      key: "alignment",
      raw: "8",
    });
    expect(sectionSet(".calib", "access", "read-only")).toEqual({
      action: "set",
      name: ".calib",
      key: "access",
      raw: '"read-only"',
    });
    expect(sectionSet(".calib", "description", "calibration flash")).toEqual({
      action: "set",
      name: ".calib",
      key: "description",
      raw: '"calibration flash"',
    });
  });
});

describe("the json text a raster's key travels as", () => {
  test("a string key goes in its quotes", () => {
    expect(rasterRaw("cycle", "10ms")).toEqual({ raw: '"10ms"' });
    expect(rasterRaw("description", "the 10 ms control task")).toEqual({
      raw: '"the 10 ms control task"',
    });
  });

  test("event goes without them - quoted, it is a string the file's loader refuses", () => {
    expect(rasterRaw("event", "1")).toEqual({ raw: "1" });
  });

  test("event is read as every field reads a number (fix round 1, I1)", () => {
    expect(rasterRaw("event", "0b11")).toEqual({
      refusal: "'0b11' is not a number in decimal notation",
    });
    expect(rasterRaw("event", "NaN")).toEqual({
      refusal: "'NaN' is not a number in decimal notation",
    });
    expect(rasterRaw("event", "+3")).toEqual({ raw: "3" });
    expect(rasterSet("10ms", "event", "0x1")).toEqual({
      refusal: "'0x1' is not a number in decimal notation",
    });
  });

  test("a set request quotes by the very key it carries", () => {
    // As `sectionSet`'s own case pins: the key reaching the request is the key that decided the
    // quoting, for each of a raster's three keys.
    expect(rasterSet("10ms", "event", "1")).toEqual({
      action: "set",
      name: "10ms",
      key: "event",
      raw: "1",
    });
    expect(rasterSet("10ms", "cycle", "20ms")).toEqual({
      action: "set",
      name: "10ms",
      key: "cycle",
      raw: '"20ms"',
    });
    expect(rasterSet("10ms", "description", "the 10 ms control task")).toEqual({
      action: "set",
      name: "10ms",
      key: "description",
      raw: '"the 10 ms control task"',
    });
  });
});

describe("declaring a raster", () => {
  test("asks for nothing until both a name and an event are typed", () => {
    expect(rasterAdd("", "3")).toBeNull();
    expect(rasterAdd("20ms", "")).toBeNull();
  });

  test("a field holding only spaces is a field not filled in, each on its own", () => {
    expect(rasterAdd(" ", "3")).toBeNull();
    expect(rasterAdd("20ms", " ")).toBeNull();
  });

  test("carries its one required key as json text, the event bare", () => {
    // The trap this pins, a section's own `add` case the other way round: `event` is judged as
    // json and is the one key `add` requires, so an event sent in quotes declares a string where
    // the model wants a whole number, and the file it writes would no longer load.
    expect(rasterAdd("20ms", "3")).toEqual({ action: "add", name: "20ms", event: "3" });
  });

  test("an event the page refuses asks for nothing (fix round 1, I1)", () => {
    expect(rasterAdd("20ms", "0x3")).toBeNull();
    expect(rasterAdd("20ms", "three")).toBeNull();
  });
});

describe("whether a raster may be removed at all", () => {
  test("only while nothing names it", () => {
    expect(rasterRemovable([])).toBe(true);
    expect(rasterRemovable([use("variable", "PumpSpeed", "Pump")])).toBe(false);
  });

  test("a component's own default blocks it exactly as a definition does", () => {
    // Honest about what this pins and what it does not. It exercises the same arm as the case
    // above - `rasterRemovable` reads the length and never the kind - so it adds no branch, and
    // it is documentation rather than a second assertion about behaviour.
    //
    // What it does fix is the contract: a component default counts as a use, so a caller handing
    // this only the definitions would offer a Remove the api refuses. That mistake lives in the
    // caller, which passes `reply.uses`, and no test here can reach it. If `rasterRemovable` ever
    // learns to read `kind`, this case stops being a duplicate and starts being the arm.
    expect(rasterRemovable([use("component", "Pump", "Pump")])).toBe(false);
  });
});

describe("why a raster cannot be removed", () => {
  test("counts the shapes naming it", () => {
    expect(rasterRemoveBlocked("10ms", 2)).toBe("2 shapes name 10ms, so it cannot be removed.");
  });

  test("says one of them in the singular, verb and all", () => {
    // Two plurals in one sentence, as a section's own case pins: `toBe` on the whole line is
    // what catches a mutation that only pluralises the noun.
    expect(rasterRemoveBlocked("1ms", 1)).toBe("1 shape names 1ms, so it cannot be removed.");
  });
});

describe("what a raster's use is, and where its row leads", () => {
  test("a definition names the component declaring it", () => {
    expect(rasterUseWhat(use("variable", "PumpSpeed", "Pump"))).toBe("a definition of Pump");
  });

  test("a component's own default says what it covers, not whose - its row already names it", () => {
    expect(rasterUseWhat(use("component", "Pump", "Pump"))).toBe("everything it produces");
  });

  test("a definition whose component the reply left out is still told apart from a default", () => {
    // `RasterUse.component` is optional on the wire and never absent in an answer about a
    // raster, so this is the shape the type admits rather than one the server sends. What it
    // must not do is read as a component's default: the two are the reason `kind` has two words.
    expect(rasterUseWhat(use("variable", "PumpSpeed", null))).toBe("a definition");
  });

  test("a definition leads to its variable, on its component's page", () => {
    expect(rasterUseRoute(use("variable", "PumpSpeed", "Pump"))).toEqual({
      page: "component",
      file: PUMP_FILE,
      variable: "PumpSpeed",
    });
  });

  test("a component's default leads to the component's page and names no variable", () => {
    // There is no variable between a component and its default to open: `RasterUse.name` is the
    // component's own name there, and a route carrying it as `variable` would open a panel for a
    // variable no file declares.
    expect(rasterUseRoute(use("component", "Pump", "Pump"))).toEqual({
      page: "component",
      file: PUMP_FILE,
    });
  });
});

describe("declaring a constant", () => {
  test("asks for nothing until both a name and a value are typed", () => {
    expect(constantAdd("", "12")).toBeNull();
    expect(constantAdd("TREND_SLOTS", "")).toBeNull();
  });

  test("a field holding only spaces is a field not filled in, each on its own", () => {
    // One field at a time, so that each `.trim()` is pinned by a case of its own: both dropped
    // together still failed the joint case this replaces, and either dropped alone survived it.
    expect(constantAdd(" ", "12")).toBeNull();
    expect(constantAdd("TREND_SLOTS", " ")).toBeNull();
  });

  test("carries the name and the value as add takes them", () => {
    expect(constantAdd("TREND_SLOTS", "12")).toEqual({
      action: "add",
      name: "TREND_SLOTS",
      raw: "12",
    });
  });

  test("a value in another notation asks for nothing, and the form says why", () => {
    // 15:M13: the constant's Value was refused in the json parser's words, where every other
    // field read hexadecimal as `Number` does.
    expect(constantAdd("TREND_SLOTS", "0x10")).toBeNull();
    expect(addedValueRefusal("0x10")).toBe("'0x10' is not a number in decimal notation");
    expect(addedValueRefusal("12")).toBeNull();
    expect(addedValueRefusal(" ")).toBeNull();
  });

  test("a value travels as json spells it, whole or fractional as it was written", () => {
    expect(constantAdd("TREND_SLOTS", "1,5")).toEqual({
      action: "add",
      name: "TREND_SLOTS",
      raw: "1.5",
    });
  });
});

describe("a constant's value", () => {
  test.each([
    // Whole where it was written whole, fractional where it was written with a point or an
    // exponent (design §2), in the digits typed, as json spells a number.
    { text: "2", raw: "2" },
    { text: "2.0", raw: "2.0" },
    { text: "2.", raw: "2.0" },
    { text: ".5", raw: "0.5" },
    { text: "+5", raw: "5" },
    { text: "007", raw: "7" },
    { text: "-0", raw: "-0" },
    { text: "1e3", raw: "1e3" },
    { text: " 1E-3 ", raw: "1e-3" },
    { text: "1,5", raw: "1.5" },
    { text: "1,234,567", raw: "1234567" },
    { text: "18446744073709551615", raw: "18446744073709551615" },
  ])("'$text' travels as $raw", ({ text, raw }) => {
    expect(constantValue(text)).toEqual({ raw });
  });

  test.each([
    { text: "0x10", says: "'0x10' is not a number in decimal notation" },
    { text: "NaN", says: "'NaN' is not a number in decimal notation" },
    {
      text: "1,000",
      says: "the comma in '1,000' could be a decimal point or a thousands separator",
    },
    { text: "", says: "'' is not a number" },
  ])("'$text' is refused: $says", ({ text, says }) => {
    expect(constantValue(text)).toEqual({ refusal: says });
  });
});

describe("where a constant is declared", () => {
  test("inside a component, where its entry is among the component's own constants", () => {
    expect(declaredInComponent("component.constants[0]")).toBe(true);
    expect(declaredInComponent("component.constants[12]")).toBe(true);
  });

  test("in a constants file, where its entry is among the file's constants", () => {
    expect(declaredInComponent("constants[0]")).toBe(false);
    expect(declaredInComponent("constants[3]")).toBe(false);
  });
});

describe("declaring a section", () => {
  test("asks for nothing until all three of its fields hold something", () => {
    expect(sectionAdd("", "read-write", "4")).toBeNull();
    expect(sectionAdd(".eol_log", "", "4")).toBeNull();
    expect(sectionAdd(".eol_log", "read-write", "")).toBeNull();
  });

  test("a field holding only spaces is a field not filled in, each on its own", () => {
    // One field at a time, as a constant's above: a reader who types a space into Alignment and
    // nothing else would otherwise be sent to the api and shown `bad-request` mid-keystroke,
    // which is the whole reason this function answers null.
    expect(sectionAdd(" ", "read-write", "4")).toBeNull();
    expect(sectionAdd(".eol_log", " ", "4")).toBeNull();
    expect(sectionAdd(".eol_log", "read-write", " ")).toBeNull();
  });

  test("carries its two required keys as json text, the access in its quotes", () => {
    // The trap this pins: `access` and `alignment` are judged as json, so an access sent bare
    // is refused and an alignment sent quoted declares a string the model will not load.
    expect(sectionAdd(".eol_log", "read-write", "8")).toEqual({
      action: "add",
      name: ".eol_log",
      access: '"read-write"',
      alignment: "8",
    });
  });

  test("an alignment the page refuses asks for nothing (fix round 1, I1)", () => {
    expect(sectionAdd(".eol_log", "read-write", "0x8")).toBeNull();
    expect(sectionAdd(".eol_log", "read-write", "1,000")).toBeNull();
  });
});

describe("what the add form says under its fields (fix round 1, M8)", () => {
  // The choice of which refusal stands there, made in the screen and outside the Vitest gate: an
  // Apply's own first, then the page's reading of the number the chosen vocabulary's field holds,
  // then the plan's.
  const fields = { raw: "", alignment: "", event: "" };

  test("the page's refusal of the field the vocabulary has", () => {
    expect(addFormRefusal("constant", { ...fields, raw: "0x10" }, null, null)).toBe(
      "'0x10' is not a number in decimal notation",
    );
    expect(addFormRefusal("section", { ...fields, alignment: "0x8" }, null, "planned")).toBe(
      "'0x8' is not a number in decimal notation",
    );
    expect(addFormRefusal("raster", { ...fields, event: "three" }, null, null)).toBe(
      "'three' is not a number",
    );
  });

  test("never another vocabulary's field", () => {
    expect(
      addFormRefusal("section", { ...fields, raw: "0x10", event: "x" }, null, null),
    ).toBeNull();
    expect(
      addFormRefusal(undefined, { raw: "0x10", alignment: "0x8", event: "x" }, null, null),
    ).toBe(null);
  });

  test("an Apply's own refusal first, and the plan's where the field reads", () => {
    expect(addFormRefusal("constant", { ...fields, raw: "0x10" }, "stale", "planned")).toBe(
      "stale",
    );
    expect(addFormRefusal("raster", { ...fields, event: "3" }, null, "event 3 is claimed")).toBe(
      "event 3 is claimed",
    );
    expect(addFormRefusal(undefined, fields, null, "planned")).toBe("planned");
  });
});

describe("why a section cannot be removed", () => {
  test("counts the definitions placing data in it", () => {
    expect(sectionRemoveBlocked(".fast_ram", 3)).toBe(
      "3 definitions place data in .fast_ram, so it cannot be removed.",
    );
  });

  test("says one of them in the singular, verb and all", () => {
    // Two plurals in one sentence, and "1 definition places" is not a substring of the other
    // spelling: `toBe` on the whole line is what catches a mutation that only pluralises one.
    expect(sectionRemoveBlocked(".calib", 1)).toBe(
      "1 definition places data in .calib, so it cannot be removed.",
    );
  });
});

describe("a plan's changes, ready to send", () => {
  const PLAN: PlanReply = {
    revision: 3,
    changes: [
      {
        file: "C:/w/constants.ddd.json",
        fingerprint: "a",
        operations: [{ op: "set", pointer: "constants[0].value", raw: "8" }],
        hunks: [{ line: 4, before: ['    "value": "16"'], after: ['    "value": "8"'] }],
      },
    ],
  };

  test("delegates to the units tab's converter - a plan is a plan whichever route previewed it", () => {
    expect(planEdit(PLAN, "the value of CELLS")).toEqual({
      changes: [
        {
          file: "C:/w/constants.ddd.json",
          fingerprint: "a",
          operations: [{ op: "set", pointer: "constants[0].value", raw: "8" }],
        },
      ],
      label: "the value of CELLS",
    });
  });

  test("a plan with nothing to change comes to no edit", () => {
    expect(planEdit({ revision: 3, changes: [] }, "the value of CELLS")).toBeNull();
  });
});

describe("an optional key emptied takes the key away", () => {
  test("a raster's cycle and description, emptied, send no raw", () => {
    expect(rasterSet("10ms", "cycle", "")).toEqual({ action: "set", name: "10ms", key: "cycle" });
    expect(rasterSet("10ms", "description", "")).toEqual({
      action: "set",
      name: "10ms",
      key: "description",
    });
    expect("raw" in rasterSet("10ms", "cycle", "")).toBe(false);
  });

  test("a section's and a constant's description, emptied, send no raw", () => {
    expect(sectionSet(".calib", "description", "")).toEqual({
      action: "set",
      name: ".calib",
      key: "description",
    });
    expect(constantDescription("LIMIT", "")).toEqual({
      action: "set",
      name: "LIMIT",
      key: "description",
    });
    expect(constantDescription("LIMIT", "the limit")).toEqual({
      action: "set",
      name: "LIMIT",
      key: "description",
      raw: '"the limit"',
    });
  });

  test("text of spaces alone is as empty as none", () => {
    expect(rasterSet("10ms", "cycle", "  ")).toEqual({ action: "set", name: "10ms", key: "cycle" });
    expect(constantDescription("LIMIT", " ")).toEqual({
      action: "set",
      name: "LIMIT",
      key: "description",
    });
  });

  test("a key that is not optional keeps what it was", () => {
    expect(sectionSet(".calib", "access", "")).toEqual({
      action: "set",
      name: ".calib",
      key: "access",
      raw: '""',
    });
    expect(rasterSet("10ms", "event", "")).toEqual({ refusal: "'' is not a number" });
  });
});
