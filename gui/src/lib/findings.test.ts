import { describe, expect, test, vi } from "vitest";
import type {
  Finding,
  FindingCounts,
  FindingsReply,
  FixReply,
  ListedFinding,
  State,
} from "../api/types";
import {
  distinctFindings,
  findingCounts,
  findingsTotal,
  fixEdit,
  keyedFindings,
  leadsElsewhere,
  namesThisVariable,
  noRouteReason,
  placeOf,
  routeHref,
  routeLabel,
  routeOf,
  selectionAfter,
  tableLine,
  toneOf,
  unreadable,
} from "./findings";
import * as paths from "./paths";
import { baseName } from "./paths";
import { SHARED_KINDS } from "./shared";

const SENSOR_HUB = "C:/work/demo/components/sensor_hub.ddd.json";
const TYPES = "C:/work/demo/types.ddd.json";
const UNITS = "C:/work/demo/units.ddd.json";
const CONSTANTS = "C:/work/demo/constants.ddd.json";
const SECTIONS = "C:/work/demo/sections.ddd.json";
const RASTERS = "C:/work/demo/rasters.ddd.json";
const PROJECT = "C:/work/demo/demo.ddd.json";

function finding(fields: Partial<Finding> = {}): Finding {
  return {
    file: SENSOR_HUB,
    check: "definition-mismatch",
    severity: "error",
    message: "'ValueA' is declared differently by component 'Controller'",
    pointer: "component.interface[2].definition",
    line: null,
    column: null,
    notes: [],
    route: { kind: "variable", name: "ValueA" },
    ...fields,
  };
}

function fileRow(path: string, kind: string, loaded: boolean) {
  return {
    path,
    kind,
    name: null,
    loaded,
    fingerprint: "z",
    findings: { error: 0, warning: 0, info: 0 },
  };
}

/** How many of `findings` there are of each severity, as `GET /api/state` counts a revision's. */
function countedBySeverity(findings: readonly Finding[]): FindingCounts {
  const counts = { error: 0, warning: 0, info: 0 };
  for (const each of findings) {
    if (each.severity !== "ignore") counts[each.severity] += 1;
  }
  return counts;
}

/** A state whose findings are these: counted, as `GET /api/state` counts a revision's, each a
 * statement of its own. */
function state(findings: Finding[]): State {
  return {
    revision: 7,
    version: 14,
    project: "C:/work/demo/demo.ddd.json",
    files: [
      {
        path: SENSOR_HUB,
        kind: "component",
        name: "SensorHub",
        loaded: true,
        fingerprint: "a",
        findings: { error: 1, warning: 0, info: 0 },
      },
      {
        path: TYPES,
        kind: "types",
        name: null,
        loaded: true,
        fingerprint: "b",
        findings: { error: 1, warning: 0, info: 0 },
      },
    ],
    counts: countedBySeverity(findings),
    statements: countedBySeverity(findings),
    failed: null,
    refused: [],
    undoable: null,
    analysing: false,
    edits: 0,
  };
}

// Destructuring keyedFindings' result by position would run into noUncheckedIndexedAccess
// (its length is not known statically), so tests read the keys through map() instead.
const keysOf = (findings: Finding[]): string[] => keyedFindings(findings).map(([, key]) => key);

test("distinct findings get distinct keys", () => {
  const a = finding({ pointer: "component.interface[0].definition" });
  const b = finding({ pointer: "component.interface[1].definition" });
  const keys = keysOf([a, b]);
  expect(keys[0]).not.toBe(keys[1]);
});

test("two findings equal in all four fields get different keys", () => {
  const keys = keysOf([finding(), finding()]);
  expect(keys[0]).not.toBe(keys[1]);
});

test("a finding keeps its key when a different finding before it in the list disappears", () => {
  const other = finding({ check: "unknown-unit", message: "a different problem" });
  const kept = finding({ pointer: "component.interface[2].definition" });
  const keyWithOther = keysOf([other, kept])[1];
  const keyWithoutOther = keysOf([kept])[0];
  expect(keyWithoutOther).toBe(keyWithOther);
});

test("the two sides of one disagreement, filed on each of its files, are said once", () => {
  const consumer = finding({ file: "/p/controller.ddd.json" });
  const producer = finding({ file: "/p/sensor_hub.ddd.json" });
  expect(distinctFindings([consumer, producer])).toEqual([consumer]);
});

test("findings that differ in severity, check or message are each kept, in order", () => {
  const listed = [
    finding(),
    finding({ severity: "warning" }),
    finding({ check: "storage-mismatch" }),
    finding({ message: "'ValueA' is declared differently by component 'UserInterface'" }),
  ];
  expect(distinctFindings(listed)).toEqual(listed);
});

describe("what the tab says about how many there are", () => {
  test.each([
    [{ error: 0, warning: 0, info: 0 }, "Nothing to report"],
    [{ error: 1, warning: 0, info: 0 }, "1 finding · 1 error"],
    [{ error: 1, warning: 1, info: 1 }, "3 findings · 1 error, 1 warning, 1 info"],
    [{ error: 2, warning: 0, info: 0 }, "2 findings · 2 errors"],
    [{ error: 0, warning: 0, info: 2 }, "2 findings · 2 infos"],
    [{ error: 0, warning: 1, info: 0 }, "1 finding · 1 warning"],
    [{ error: 3, warning: 0, info: 1 }, "4 findings · 3 errors, 1 info"],
  ])("%#: from the statements the state counts", (counts, says) => {
    expect(findingCounts(counts, false)).toBe(says);
  });

  // Spec 6: while an edit waits for its analysis, or one runs, the counts may be about to change,
  // and the line ends by saying so.
  test.each([
    [{ error: 0, warning: 0, info: 0 }, "Nothing to report · updating"],
    [{ error: 1, warning: 0, info: 0 }, "1 finding · 1 error · updating"],
    [{ error: 0, warning: 0, info: 1 }, "1 finding · 1 info · updating"],
    [{ error: 2, warning: 3, info: 0 }, "5 findings · 2 errors, 3 warnings · updating"],
    [{ error: 1, warning: 1, info: 2 }, "4 findings · 1 error, 1 warning, 2 infos · updating"],
  ])("%#: about to change, it says so at its end", (counts, says) => {
    expect(findingCounts(counts, true)).toBe(says);
  });

  test("every severity counted together is how many there are in all", () => {
    expect(findingsTotal({ error: 1, warning: 2, info: 3 })).toBe(6);
    expect(findingsTotal({ error: 0, warning: 0, info: 0 })).toBe(0);
  });

  // The Table tab's line: errors and warnings, each counted even at none, as the table's own two
  // columns count them - an info has no column, and the line says nothing of infos.
  test.each([
    [{ error: 0, warning: 0, info: 0 }, "0 errors, 0 warnings"],
    [{ error: 1, warning: 1, info: 0 }, "1 error, 1 warning"],
    [{ error: 2, warning: 3, info: 4 }, "2 errors, 3 warnings"],
    [{ error: 1, warning: 12, info: 1 }, "1 error, 12 warnings"],
  ])("%#: the Table tab's line, current", (counts, says) => {
    expect(tableLine(counts, false)).toBe(says);
  });

  test.each([
    [{ error: 0, warning: 0, info: 0 }, "0 errors, 0 warnings · updating"],
    [{ error: 1, warning: 1, info: 0 }, "1 error, 1 warning · updating"],
    [{ error: 3, warning: 1, info: 7 }, "3 errors, 1 warning · updating"],
  ])("%#: the Table tab's line, about to change", (counts, says) => {
    expect(tableLine(counts, true)).toBe(says);
  });
});

describe("what the Findings tab keeps of a selected finding", () => {
  const listed = (key: string, fields: Partial<Finding> = {}): ListedFinding => ({
    ...finding(fields),
    key,
  });
  const reply = (...findings: ListedFinding[]): FindingsReply => ({
    revision: 8,
    total: findings.length,
    offset: 0,
    findings,
  });
  const selected = listed("b");

  test("nothing, with nothing selected", () => {
    expect(selectionAfter(undefined, reply(listed("b")))).toEqual({
      selected: undefined,
      gone: false,
    });
  });

  test("the finding as it is kept, until a reply about it has come", () => {
    expect(selectionAfter(selected, undefined).selected).toBe(selected);
    expect(selectionAfter(selected, undefined).gone).toBe(false);
  });

  test("the reply's own report of it, kept: what the panel shows until the next reply comes", () => {
    // Its notes and its route the newest revision's - and kept as the selection, so that while
    // the next revision's reply is asked for the panel goes on showing this report, never the
    // finding as it was first selected.
    const moved = listed("b", {
      notes: [{ message: "reference declaration", file: TYPES, pointer: "types[1]" }],
      route: null,
    });
    const kept = selectionAfter(selected, reply(listed("a"), moved));
    expect(kept.selected).toBe(moved);
    expect(kept.gone).toBe(false);
    expect(selectionAfter(kept.selected, undefined).selected).toBe(moved);
  });

  // A declaration above it taken out, or put in: the server keys a finding by its place too, so
  // the same finding comes back under another key, its pointer moved.
  const HERE = "component.interface[2].definition";
  const ABOVE = "component.interface[1].definition";
  const BELOW = "component.interface[3].definition";

  test("its place moved, the reply's report of the same words in its file is kept in its stead", () => {
    const at = listed("b", { pointer: HERE });
    const moved = listed("b moved", { pointer: ABOVE });
    expect(selectionAfter(at, reply(moved))).toEqual({ selected: moved, gone: false });
  });

  test("its place moved, of two reports of the same words the panel follows the first", () => {
    const at = listed("b", { pointer: HERE });
    const first = listed("a", { pointer: ABOVE });
    const second = listed("c", { pointer: BELOW });
    expect(selectionAfter(at, reply(first, second))).toEqual({ selected: first, gone: false });
  });

  test("its own key reported, it is kept, before a report of the same words met first", () => {
    const at = listed("b", { pointer: HERE });
    const alike = listed("a", { pointer: ABOVE });
    const own = listed("b", { pointer: HERE });
    expect(selectionAfter(at, reply(alike, own)).selected).toBe(own);
  });

  test.each([
    ["other words", { message: "'ValueA' is declared differently by component 'Pump'" }],
    ["another severity", { severity: "warning" as const }],
    ["another check", { check: "unknown-unit" }],
    ["another file", { file: TYPES }],
  ])(
    "nothing, and gone, where the reply no longer reports its key nor its words: %s",
    (_, fields) => {
      const at = listed("b", { pointer: HERE });
      expect(selectionAfter(at, reply(listed("a", { ...fields, pointer: ABOVE })))).toEqual({
        selected: undefined,
        gone: true,
      });
    },
  );

  test("nothing, and gone, where the reply reports nothing", () => {
    expect(selectionAfter(selected, reply())).toEqual({ selected: undefined, gone: true });
  });
});

describe("where a finding leads", () => {
  test("a variable, by name", () => {
    const one = finding();
    expect(routeLabel(one, state([one]))).toBe("Open ValueA");
    expect(routeHref(one)).toBe(
      `/component?file=${encodeURIComponent(SENSOR_HUB)}&variable=ValueA`,
    );
  });

  test("a values grid, by the object's name", () => {
    const one = finding({ check: "init-invalid", route: { kind: "values", name: "ValueA" } });
    expect(routeLabel(one, state([one]))).toBe("Open ValueA");
    expect(routeHref(one)).toBe(
      `/component?file=${encodeURIComponent(SENSOR_HUB)}&variable=ValueA&view=values`,
    );
    expect(routeOf(one)).toEqual({
      page: "component",
      file: SENSOR_HUB,
      variable: "ValueA",
      view: "values",
    });
  });

  test("a unit, by its spelling", () => {
    const one = finding({ check: "unknown-unit", route: { kind: "unit", name: "degC" } });
    expect(routeLabel(one, state([one]))).toBe("Open degC");
    expect(routeHref(one)).toBe("/project?view=units&unit=degC");
  });

  test("a type, by its name", () => {
    const one = finding({ check: "duplicate-type", route: { kind: "type", name: "Sensor_t" } });
    expect(routeLabel(one, state([one]))).toBe("Open Sensor_t");
    expect(routeHref(one)).toBe("/project?view=types&type=Sensor_t");
  });

  test("a constant, by its name - the one route kind whether or not it is declared", () => {
    // unknown-constant names one no file declares, the same route a duplicate-constant or a
    // dimension-value on an already-declared one would carry - the tab's own `isDeclared` is
    // what tells the two apart, not this route (design §2).
    const one = finding({
      check: "unknown-constant",
      route: { kind: "constant", name: "TREND_SLOTS" },
    });
    expect(routeLabel(one, state([one]))).toBe("Open TREND_SLOTS");
    expect(routeHref(one)).toBe("/project?view=shared&kind=constant&name=TREND_SLOTS");
    expect(routeOf(one)).toEqual({
      page: "project",
      view: "shared",
      kind: "constant",
      name: "TREND_SLOTS",
    });
  });

  test("a section, by its name - the same one route kind whether or not it is declared", () => {
    // Three of the four checks filed at a definition's own `section` key answer this route
    // (measured on 2064f2d: unknown-section, section-access, section-alignment); the fourth,
    // consumer-storage, is about the declaration and keeps its own variable route unchanged.
    const one = finding({
      check: "unknown-section",
      route: { kind: "section", name: ".calib" },
    });
    expect(routeLabel(one, state([one]))).toBe("Open .calib");
    expect(routeHref(one)).toBe("/project?view=shared&kind=section&name=.calib");
    expect(routeOf(one)).toEqual({
      page: "project",
      view: "shared",
      kind: "section",
      name: ".calib",
    });
  });

  test("a raster, by its name - the same one route kind whether or not it is declared", () => {
    // unknown-raster is filed at both shapes a raster is named at (finding_routes.py:51) and is
    // the only one of the definition-side raster checks that is about the raster itself -
    // consumer-raster and raster-kind are about the declaration instead, two of
    // ABOUT_THE_DECLARATION's three members (the third, consumer-storage, is a section's).
    const one = finding({
      check: "unknown-raster",
      route: { kind: "raster", name: "10ms" },
    });
    expect(routeLabel(one, state([one]))).toBe("Open 10ms");
    expect(routeHref(one)).toBe("/project?view=shared&kind=raster&name=10ms");
    expect(routeOf(one)).toEqual({
      page: "project",
      view: "shared",
      kind: "raster",
      name: "10ms",
    });
  });

  test("a component, by the name its file gives it", () => {
    const one = finding({ route: { kind: "component", name: null } });
    expect(routeLabel(one, state([one]))).toBe("Open SensorHub");
    expect(routeHref(one)).toBe(`/component?file=${encodeURIComponent(SENSOR_HUB)}`);
  });

  test("a component the analysis has not listed, by its own file name", () => {
    const elsewhere = finding({
      file: "C:/elsewhere.ddd.json",
      route: { kind: "component", name: null },
    });
    expect(routeLabel(elsewhere, state([elsewhere]))).toBe("Open elsewhere.ddd.json");
  });

  test("a file, by its own row on the Files tab - the route empty-vocabulary and include-empty share", () => {
    const one = finding({
      check: "empty-vocabulary",
      severity: "info",
      file: CONSTANTS,
      pointer: "constants",
      route: { kind: "file", name: CONSTANTS },
    });
    expect(routeLabel(one, state([one]))).toBe("Open constants.ddd.json");
    expect(routeHref(one)).toBe(`/project?view=files&path=${encodeURIComponent(CONSTANTS)}`);
    expect(routeOf(one)).toEqual({ page: "project", view: "files", path: CONSTANTS });
  });

  test("a file inside a subdirectory, named relative to the project rather than by its base name", () => {
    // `sensors/a.ddd.json` says which of two identically-named files a `baseName` alone,
    // repeated across directories, could not.
    const nested = "C:/work/demo/sensors/a.ddd.json";
    const one = finding({
      check: "include-empty",
      file: PROJECT,
      pointer: "project.includes[1]",
      route: { kind: "file", name: nested },
    });
    expect(routeLabel(one, state([one]))).toBe("Open sensors/a.ddd.json");
  });

  test("a file outside the project's own directory, named by its base name", () => {
    // The fallback `routeLabel`'s `component` arm always takes: a path a `../` entry reached
    // does not sit under the project's own directory, so there is no relative spelling to prefer.
    const outside = "D:/elsewhere/x.ddd.json";
    const one = finding({
      check: "include-empty",
      file: PROJECT,
      pointer: "project.includes[2]",
      route: { kind: "file", name: outside },
    });
    expect(routeLabel(one, state([one]))).toBe("Open x.ddd.json");
  });

  test("nowhere, when the answer says so", () => {
    const one = finding({ route: null });
    expect(routeLabel(one, state([one]))).toBeNull();
    expect(routeHref(one)).toBeNull();
    expect(routeOf(one)).toBeNull();
  });

  test("to no address, where it leads to a unit no address can carry", () => {
    // Half of a surrogate pair alone, which a json file can state as an escape (`hrefOf`): no
    // link is drawn, and the route itself is still the screen's.
    const unit = `${String.fromCharCode(0xd800)}x`;
    const one = finding({ check: "unknown-unit", route: { kind: "unit", name: unit } });
    expect(routeHref(one)).toBeNull();
    expect(routeOf(one)).toEqual({ page: "project", view: "units", unit });
  });

  test("to the component's own page, for every kind whose route names nothing", () => {
    const kinds = [
      "component",
      "variable",
      "unit",
      "type",
      "values",
      "constant",
      "section",
      "raster",
      "file",
    ] as const;
    for (const kind of kinds) {
      const one = finding({ route: { kind, name: null } });
      expect(routeOf(one), kind).toEqual({ page: "component", file: SENSOR_HUB });
    }
  });

  test("to the component's own page, for a kind a newer server names", () => {
    const one = finding({ route: { kind: "widget" as never, name: "w" } });
    expect(routeOf(one)).toEqual({ page: "component", file: SENSOR_HUB });
  });

  test("the route itself is what a screen navigates to", () => {
    // The address and the route are one answer in two forms: a link carries the address, and
    // the screen hands the route to the app's own navigate.
    expect(routeOf(finding())).toEqual({
      page: "component",
      file: SENSOR_HUB,
      variable: "ValueA",
    });
  });
});

describe("why a finding leads nowhere", () => {
  test("names its file as the caller does, told apart from a namesake by its path", () => {
    const one = finding({});
    const withFiles = state([one]);
    withFiles.files = [
      ...withFiles.files.filter((file) => file.path !== one.file),
      fileRow(one.file, "component", false),
    ];
    const named = (path: string) => (path === one.file ? "components/sensor_hub.ddd.json" : path);
    expect(noRouteReason(one, withFiles, named)).toBe(
      "components/sensor_hub.ddd.json did not load",
    );
    expect(noRouteReason(one, withFiles)).toBe("sensor_hub.ddd.json did not load");
  });

  test("where it leads is a name no address can carry", () => {
    // Its file loaded and has a page, and the place is still there: what is missing is the
    // address, which `hrefOf` does not write for half of a surrogate pair alone. Read as a route
    // the server left out, it would say there is nothing at that place any more.
    const one = finding({
      check: "unknown-unit",
      pointer: "component.interface[0].definition.unit",
      route: { kind: "unit", name: `${String.fromCharCode(0xd800)}x` },
    });
    expect(noRouteReason(one, state([one]))).toBe("No address can carry the name it leads to");
  });

  test("a route an address carries is never said to lack one", () => {
    // A panel draws the reason only where it draws no link, which a route with an address always
    // has; a caller drawing it anyway must not read that no address can carry where it leads.
    const one = finding({
      check: "unknown-unit",
      pointer: "component.interface[0].definition.unit",
      route: { kind: "unit", name: "degC" },
    });
    expect(noRouteReason(one, state([one]))).not.toBe("No address can carry the name it leads to");
  });

  test("its file did not load", () => {
    const one = finding({ route: null });
    const half = state([one]);
    half.files = half.files.map((file) =>
      file.path === SENSOR_HUB ? { ...file, loaded: false } : file,
    );
    expect(noRouteReason(one, half)).toBe("sensor_hub.ddd.json did not load");
  });

  test("a finding on a units file no longer says it has no page", () => {
    // Units have had a page since part 2 and types since part 6, and `duplicate-unit` now routes
    // to the unit it names, so the fixture this test used to carry - that finding with a null
    // route - is a state the server no longer produces. What is left for a units file is a
    // pointer the file has moved on from, and that is what the reason says.
    const one = finding({ file: UNITS, check: "duplicate-unit", pointer: "units[9]", route: null });
    const withUnits = state([one]);
    withUnits.files = [
      ...withUnits.files,
      {
        path: UNITS,
        kind: "units",
        name: null,
        loaded: true,
        fingerprint: "c",
        findings: { error: 1, warning: 0, info: 0 },
      },
    ];
    expect(noRouteReason(one, withUnits)).toBe("There is nothing at that place any more");
  });

  test("a finding on a constants file no longer says it has no page", () => {
    // Part 13 gives constants a page, so a constants file joins `component` in the set the
    // check reads from - what is left of this finding is that its pointer is empty, the same
    // reason a component's own project-wide finding gets.
    const one = finding({
      file: CONSTANTS,
      check: "duplicate-constant",
      pointer: "",
      route: null,
    });
    const withConstants = state([one]);
    withConstants.files = [
      ...withConstants.files,
      {
        path: CONSTANTS,
        kind: "constants",
        name: null,
        loaded: true,
        fingerprint: "d",
        findings: { error: 1, warning: 0, info: 0 },
      },
    ];
    expect(noRouteReason(one, withConstants)).toBe(
      "It is about the project rather than a place in a file",
    );
  });

  test("a finding on a sections file no longer says it has no page", () => {
    // Sections have a page now, so a sections file joins `component`, `constants`, `types` and
    // `units` in the set the check reads from - what is left of this finding is a pointer the
    // file has moved on from, the same reason a units file's own duplicate check gets.
    const one = finding({
      file: SECTIONS,
      check: "duplicate-section",
      pointer: "sections[0]",
      route: null,
    });
    const withSections = state([one]);
    withSections.files = [
      ...withSections.files,
      {
        path: SECTIONS,
        kind: "sections",
        name: null,
        loaded: true,
        fingerprint: "e",
        findings: { error: 1, warning: 0, info: 0 },
      },
    ];
    expect(noRouteReason(one, withSections)).toBe("There is nothing at that place any more");
  });

  test("a finding on a rasters file no longer says it has no page", () => {
    // Rasters have a tab now, so a rasters file joins `component`, `constants`, `types`, `units`
    // and `sections` in the set the check reads from - what is left of this finding is a pointer
    // the file has moved on from, the same reason a sections file's own duplicate check gets.
    const one = finding({
      file: RASTERS,
      check: "duplicate-raster",
      pointer: "rasters[0]",
      route: null,
    });
    const withRasters = state([one]);
    withRasters.files = [
      ...withRasters.files,
      {
        path: RASTERS,
        kind: "rasters",
        name: null,
        loaded: true,
        fingerprint: "f",
        findings: { error: 1, warning: 0, info: 0 },
      },
    ];
    expect(noRouteReason(one, withRasters)).toBe("There is nothing at that place any more");
  });

  test("a file of a kind that still has no page says so", () => {
    // Every word `session.KINDS` (session.py:46) reads a file's kind from has joined `SHOWN` by
    // now except `project` itself - the rasters fixture used to be this test, until rasters got
    // their own tab above; the project's own description file is what is left to exercise the
    // branch with.
    const one = finding({ file: PROJECT, route: null });
    const withProject = state([one]);
    withProject.files = [
      ...withProject.files,
      {
        path: PROJECT,
        kind: "project",
        name: null,
        loaded: true,
        fingerprint: "g",
        findings: { error: 1, warning: 0, info: 0 },
      },
    ];
    expect(noRouteReason(one, withProject)).toBe(
      "demo.ddd.json is a project file, which has no page yet",
    );
  });

  test("it names no place in a file", () => {
    const one = finding({ pointer: "", route: null, check: "missing-producer" });
    expect(noRouteReason(one, state([one]))).toBe(
      "It is about the project rather than a place in a file",
    );
  });

  test("a finding about a whole vocabulary file says so, not that its place is gone", () => {
    // `empty-vocabulary` is drawn at the file's own list - `constants` here - which is still
    // there, empty: the finding leads nowhere because no panel shows a file whole, not because
    // the file moved on. Reached through the last line, this read "there is nothing at that
    // place any more" about a place the file plainly has.
    const one = finding({
      file: CONSTANTS,
      check: "empty-vocabulary",
      severity: "info",
      pointer: "constants",
      route: null,
    });
    const withConstants = state([one]);
    withConstants.files = [...withConstants.files, fileRow(CONSTANTS, "constants", true)];
    expect(noRouteReason(one, withConstants)).toBe(
      "It is about the whole of constants.ddd.json rather than one entry of it",
    );
  });

  test("a file of the tab's own kind that did not load is named", () => {
    const one = finding({});
    const withFiles = state([one]);
    withFiles.files = [
      ...withFiles.files,
      fileRow("C:/work/demo/constants.ddd.json", "constants", false),
    ];
    expect(unreadable(withFiles, ["constants"])).toEqual({
      own: ["constants.ddd.json"],
      untold: [],
    });
  });

  test("a file that did not load without saying what kind it is counts as untold", () => {
    // `session.kind_of` reads the kind off the document's own top-level key, so a file nobody could
    // parse has none to read - it answers "unknown", correctly, because a constants file and a
    // types file are indistinguishable when neither could be read. Filtering by kind alone, every
    // tab's banner missed the commonest way a file fails: an editor saving it half-written.
    const one = finding({});
    const withFiles = state([one]);
    withFiles.files = [
      ...withFiles.files,
      fileRow("C:/work/demo/sizes.ddd.json", "unknown", false),
    ];
    expect(unreadable(withFiles, ["constants"])).toEqual({
      own: [],
      untold: ["sizes.ddd.json"],
    });
  });

  test("a file that loaded is named in neither list, whatever its kind", () => {
    const one = finding({});
    const withFiles = state([one]);
    withFiles.files = [
      ...withFiles.files,
      fileRow("C:/work/demo/constants.ddd.json", "constants", true),
      fileRow("C:/work/demo/odd.ddd.json", "unknown", true),
    ];
    expect(unreadable(withFiles, ["constants"])).toEqual({ own: [], untold: [] });
  });

  test("no state at all names nothing", () => {
    // The tabs read this while the first revision is still being analysed.
    expect(unreadable(null, ["types"])).toEqual({ own: [], untold: [] });
  });

  describe("two files of one name that did not load", () => {
    // By their names alone, both read `types.ddd.json`, and a reader sent to repair one opened
    // whichever came first. Named as the server's refusals name them (`ddd.gui.api._unread`):
    // by as much of their paths as tells them apart, among every file that did not load.

    test("in different folders, both of the tab's own kind, are named apart", () => {
      const one = finding({});
      const withFiles = state([one]);
      withFiles.files = [
        ...withFiles.files,
        fileRow("C:/work/demo/x/types.ddd.json", "types", false),
        fileRow("C:/work/demo/y/types.ddd.json", "types", false),
      ];
      expect(unreadable(withFiles, ["types"])).toEqual({
        own: ["x/types.ddd.json", "y/types.ddd.json"],
        untold: [],
      });
    });

    test("are named apart across the two lists, one of the tab's kind and one of none", () => {
      const one = finding({});
      const withFiles = state([one]);
      withFiles.files = [
        ...withFiles.files,
        fileRow("C:/work/demo/x/constants.ddd.json", "constants", false),
        fileRow("C:/work/demo/y/constants.ddd.json", "unknown", false),
      ];
      expect(unreadable(withFiles, SHARED_KINDS)).toEqual({
        own: ["x/constants.ddd.json"],
        untold: ["y/constants.ddd.json"],
      });
    });

    test("are named apart where the tab lists only one of them", () => {
      // A component of the same name that did not load is named in neither list here, and is
      // named `x/b.ddd.json` wherever the server names it: the file the tab names is named as
      // the server names it too, the same file one name across the page.
      const one = finding({});
      const withFiles = state([one]);
      withFiles.files = [
        ...withFiles.files,
        fileRow("C:/work/demo/x/b.ddd.json", "component", false),
        fileRow("C:/work/demo/y/b.ddd.json", "types", false),
      ];
      expect(unreadable(withFiles, ["types"])).toEqual({ own: ["y/b.ddd.json"], untold: [] });
    });

    test("thousands of them are named in one pass, never compared pair by pair", () => {
      // Every component of a large project failing at once: named pairwise, 3,334 files took
      // about two seconds on each render of the Types and Shared files tabs (B11-35). Held by
      // what is asked of the naming, never by the clock: it is asked once for all of them.
      const one = finding({});
      const withFiles = state([one]);
      withFiles.files = Array.from({ length: 3334 }, (_, at) =>
        fileRow(
          `C:/work/demo/c${at % 50}/c${at}.ddd.json`,
          at % 2 === 0 ? "types" : "unknown",
          false,
        ),
      );
      const together = vi.spyOn(paths, "namedAmong");
      const pairwise = vi.spyOn(paths, "toldApart");
      try {
        const named = unreadable(withFiles, ["types"]);
        expect(together).toHaveBeenCalledTimes(1);
        expect(together.mock.calls[0]?.[0]).toHaveLength(3334);
        expect(pairwise).not.toHaveBeenCalled();
        expect(named.own).toHaveLength(1667);
        expect(named.untold).toHaveLength(1667);
        expect(named.own[0]).toBe("c0.ddd.json");
      } finally {
        together.mockRestore();
        pairwise.mockRestore();
      }
    });

    test("a file of a name no other has is named by its name alone beside them", () => {
      const one = finding({});
      const withFiles = state([one]);
      withFiles.files = [
        ...withFiles.files,
        fileRow("C:/work/demo/x/types.ddd.json", "types", false),
        fileRow("C:/work/demo/y/types.ddd.json", "types", false),
        fileRow("C:/work/demo/y/limits.ddd.json", "types", false),
      ];
      expect(unreadable(withFiles, ["types"])).toEqual({
        own: ["x/types.ddd.json", "y/types.ddd.json", "limits.ddd.json"],
        untold: [],
      });
    });
  });

  describe("a tab whose table holds more than one vocabulary", () => {
    // The Shared files tab asks for both its file kinds in one call, so a failed sections file
    // must be named beside a failed constants file rather than dropped because it was not the
    // one kind the tab used to ask about (ruling R1, moved here from Task 7). These call
    // `unreadable` with `SHARED_KINDS` itself - the very list `SharedPage` passes - rather than a
    // copy of it: asserting `SHARED_KINDS` equals a literal would repeat the source and prove
    // nothing, but dropping either word from it fails "one of each at once" below, which is the
    // property that actually matters (ruling 7).

    test("a constants file alone", () => {
      const one = finding({});
      const withFiles = state([one]);
      withFiles.files = [...withFiles.files, fileRow(CONSTANTS, "constants", false)];
      expect(unreadable(withFiles, SHARED_KINDS)).toEqual({
        own: ["constants.ddd.json"],
        untold: [],
      });
    });

    test("a sections file alone", () => {
      const one = finding({});
      const withFiles = state([one]);
      withFiles.files = [...withFiles.files, fileRow(SECTIONS, "sections", false)];
      expect(unreadable(withFiles, SHARED_KINDS)).toEqual({
        own: ["sections.ddd.json"],
        untold: [],
      });
    });

    test("a rasters file alone", () => {
      // Pins SHARED_KINDS's own third word: drop "rasters" from it and this is the test that
      // dies, since `unreadable` would then filter this very file out of `own`.
      const one = finding({});
      const withFiles = state([one]);
      withFiles.files = [...withFiles.files, fileRow(RASTERS, "rasters", false)];
      expect(unreadable(withFiles, SHARED_KINDS)).toEqual({
        own: ["rasters.ddd.json"],
        untold: [],
      });
    });

    test("one of each at once", () => {
      const one = finding({});
      const withFiles = state([one]);
      withFiles.files = [
        ...withFiles.files,
        fileRow(CONSTANTS, "constants", false),
        fileRow(SECTIONS, "sections", false),
      ];
      expect(unreadable(withFiles, SHARED_KINDS)).toEqual({
        own: ["constants.ddd.json", "sections.ddd.json"],
        untold: [],
      });
    });

    test("a file of neither kind is named in neither list, even though it failed to load", () => {
      // The blind spot a mutant found: `file.kind !== "unknown" && kinds.length > 0` also answers
      // `own` correctly for every case above, because every one of them asks about a kind the
      // failed file actually has. A types file failing to load must not be laid at this tab's
      // door - the reader would go fix the wrong file - which only `kinds.includes(file.kind)`
      // itself, not "is this kind known and were any kinds asked for", tells apart.
      const one = finding({});
      const withFiles = state([one]);
      withFiles.files = [...withFiles.files, fileRow(TYPES, "types", false)];
      expect(unreadable(withFiles, SHARED_KINDS)).toEqual({ own: [], untold: [] });
    });
  });

  test("the declaration it names has moved since the analysis read the file", () => {
    // The server answers no route for a pointer whose declaration the file no longer holds
    // there - `ddd.finding_routes.route_of`. The file is a loaded component all the same, so
    // the reason must not tell the reader it is a finding about the project.
    const one = finding({ route: null });
    expect(noRouteReason(one, state([one]))).toBe("There is nothing at that place any more");
  });

  test("the unit it was filed on is no longer stated there", () => {
    const one = finding({
      check: "unknown-unit",
      pointer: "component.interface[2].definition.unit",
      route: null,
    });
    expect(noRouteReason(one, state([one]))).toBe("There is nothing at that place any more");
  });

  test("its file is not one the analysis listed", () => {
    const one = finding({ file: "C:/elsewhere.ddd.json", route: null });
    expect(noRouteReason(one, state([one]))).toBe(
      "elsewhere.ddd.json is not a file of this project",
    );
  });
});

describe("whether a finding in a component's list leads elsewhere", () => {
  test("a variable route on this very file still leads somewhere - it opens that panel", () => {
    expect(leadsElsewhere(finding(), SENSOR_HUB)).toBe(true);
  });

  test("a unit route always leads elsewhere, whichever file is asking", () => {
    const one = finding({ check: "unknown-unit", route: { kind: "unit", name: "degC" } });
    expect(leadsElsewhere(one, SENSOR_HUB)).toBe(true);
  });

  test("a bare component route naming this very file is the page already open - no link", () => {
    const one = finding({ route: { kind: "component", name: null } });
    expect(leadsElsewhere(one, SENSOR_HUB)).toBe(false);
  });

  test("that same bare route still leads elsewhere from a different file's page", () => {
    const one = finding({ route: { kind: "component", name: null } });
    expect(leadsElsewhere(one, TYPES)).toBe(true);
  });

  test("nowhere to lead when the answer says so", () => {
    expect(leadsElsewhere(finding({ route: null }), SENSOR_HUB)).toBe(false);
  });
});

describe("whether a finding in a variable's panel names that very variable", () => {
  test("its route names the variable whose panel this is", () => {
    expect(namesThisVariable(finding(), "ValueA")).toBe(true);
  });

  test("its route names a different variable", () => {
    expect(namesThisVariable(finding(), "ValueB")).toBe(false);
  });

  test("its route is a bare component page, naming no variable at all", () => {
    const one = finding({ route: { kind: "component", name: null } });
    expect(namesThisVariable(one, "ValueA")).toBe(false);
  });

  test("its route is a unit, not a place on any component's page", () => {
    const one = finding({ check: "unknown-unit", route: { kind: "unit", name: "degC" } });
    expect(namesThisVariable(one, "ValueA")).toBe(false);
  });

  test("nowhere to lead when the answer says so", () => {
    expect(namesThisVariable(finding({ route: null }), "ValueA")).toBe(false);
  });
});

describe("the edit a chosen fix comes to", () => {
  const reply: FixReply = {
    revision: 7,
    fixes: [
      {
        title: "Give 'ValueA' an id",
        changes: [
          {
            file: SENSOR_HUB,
            fingerprint: "a",
            operations: [
              { op: "set", pointer: "component.interface[2].definition.id", raw: '"rbdtf7g2eey1"' },
            ],
            hunks: [],
          },
        ],
      },
    ],
  };

  test("the one it names", () => {
    const edit = fixEdit(reply, "Give 'ValueA' an id", "the identity of ValueA");
    expect(edit?.changes).toHaveLength(1);
    expect(edit?.label).toBe("the identity of ValueA");
  });

  test("nothing for a title the answer does not carry, or a fix that changes nothing", () => {
    expect(fixEdit(reply, "Give 'ValueB' an id", "the identity of ValueB")).toBeNull();
    expect(fixEdit({ revision: 7, fixes: [{ title: "t", changes: [] }] }, "t", "t")).toBeNull();
  });

  test("nothing when the one file it would touch ends up with nothing to write", () => {
    // A PlannedChange's own operations can be empty (a file listed but computed to no edit);
    // fixEdit narrows Changes' non-empty tuple by dropping such a change, same as planEdit does.
    expect(
      fixEdit(
        {
          revision: 7,
          fixes: [
            { title: "t", changes: [{ file: TYPES, fingerprint: "b", operations: [], hunks: [] }] },
          ],
        },
        "t",
        "t",
      ),
    ).toBeNull();
  });
});

describe("where a finding is, said for a finding that leads nowhere", () => {
  const name = (path: string) => baseName(path);

  test("a line and a column are said as `ddd check` says them", () => {
    const one = finding({ route: null, pointer: "", line: 15, column: 56 });
    expect(placeOf(one, name)).toBe("sensor_hub.ddd.json:15:56");
  });

  test("a line alone is said without a column", () => {
    expect(placeOf(finding({ route: null, pointer: "", line: 15 }), name)).toBe(
      "sensor_hub.ddd.json:15",
    );
  });

  test("the file is named as the caller names it", () => {
    const one = finding({ route: null, pointer: "", line: 1, column: 2 });
    expect(placeOf(one, () => "baseline sensor_hub.ddd.json")).toBe(
      "baseline sensor_hub.ddd.json:1:2",
    );
  });

  test("without a line, it is the pointer", () => {
    const one = finding({ route: null, pointer: "component.interface[0].definition.volatile" });
    expect(placeOf(one, name)).toBe("component.interface[0].definition.volatile");
  });

  test("a finding with neither a line nor a pointer names no place", () => {
    expect(placeOf(finding({ route: null, pointer: "" }), name)).toBeNull();
  });
});

describe("how a severity is toned, wherever a chip or a row shows one", () => {
  // One decision for every chip: an info is the quiet tone the Findings tab gives it, never a
  // warning's amber (a missing-id read amber on a component, grey on the tab).
  test.each([
    ["error", "error"],
    ["warning", "warning"],
    ["info", "neutral"],
  ] as const)("%s is toned %s", (severity, tone) => {
    expect(toneOf(severity)).toBe(tone);
  });
});
