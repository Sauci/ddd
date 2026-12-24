import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { Locator } from "@playwright/test";
import {
  CONTROLLER,
  type Frame,
  failing,
  framesWatched,
  held,
  namingAScalarType,
  openValues,
  paste,
  pasteWhereFocused,
  placed,
  replaced,
  SENSOR_HUB,
  SERVER_FAILED,
  scrolledIntoView,
  twoFrames,
  typeCurveA,
  USER_INTERFACE,
  watchFrames,
  widenBlockA,
  withinBox,
  writeBlockAInit,
  writeUnseen,
} from "./demo";
import { CHANGE_ANALYSIS_WAIT_MS, caughtUpAfter, expect, test } from "./fixtures";

/** A declaration's own definition, read back from a file of the copy - the same untyped shape
 * findings.spec.ts's own `valueH` reads a declaration's definition as. */
function definitionOf(directory: string, file: string, name: string) {
  const data = JSON.parse(readFileSync(join(directory, file), "utf8"));
  return data.component.interface.find(
    (declaration: { definition: { name: string } }) => declaration.definition.name === name,
  ).definition;
}

/** Each of a single row's own cells, left to right - `elementLabel`'s own one-based aria-labels,
 * checked one at a time rather than as one collection: `toHaveValues` is for a `<select>`'s own
 * chosen options, not a set of plain `<input>`s, and strict-mode-violates on six of them. */
async function expectRow(grid: Locator, values: readonly string[]): Promise<void> {
  for (const [index, value] of values.entries()) {
    await expect(grid.getByRole("textbox", { name: `element ${index + 1}` })).toHaveValue(value);
  }
}

/** ValueB's own `"init": 0,` taken out of SensorHub, the one declaration producing it: a shaped
 * object stating nothing, which the startup code zeroes. */
function stateNothingOfValueB(directory: string): void {
  const path = join(directory, SENSOR_HUB);
  const changed = replaced(path, readFileSync(path, "utf8"), /\n\s*"init": 0,/, "", "ValueB");
  writeFileSync(path, changed, "utf8");
}

/** SensorHub's declaration of ValueB taken out, the file rewritten whole: Controller and
 * UserInterface still read ValueB, and nothing produces it. */
function producedByNobody(directory: string): void {
  const path = join(directory, SENSOR_HUB);
  const data = JSON.parse(readFileSync(path, "utf8"));
  const kept = data.component.interface.filter(
    (declaration: { definition: { name: string } }) => declaration.definition.name !== "ValueB",
  );
  if (kept.length !== data.component.interface.length - 1) {
    throw new Error(`${SENSOR_HUB} declares ValueB other than once`);
  }
  data.component.interface = kept;
  writeFileSync(path, `${JSON.stringify(data, null, 2)}\n`, "utf8");
}

/** BlockA made a uint64 block of two holding `init`, which is written as text: a number past 2^53
 * is what the journeys using this are about, and as a number here it would already be the double
 * nearest it. */
function bigBlockA(init: string): (directory: string) => void {
  return (directory) => {
    const path = join(directory, USER_INTERFACE);
    const changed = replaced(
      path,
      readFileSync(path, "utf8"),
      /("datatype": )"uint8"([\s\S]*?"dimensions": )\[\s*8\s*\]([\s\S]*?"init": )\[[^\]]*\]/,
      `$1"uint64"$2[2]$3${init}`,
      "BlockA",
    );
    writeFileSync(path, changed, "utf8");
  };
}

/** `text` typed into `cell` key by key, as a reader types it: a click into the cell, the cell
 * emptied with `clear()`, then each key pressed in turn. A grid cell is a field that handles keys,
 * so `.fill()` - which sets the value in one step - never meets the grid's own handling of a key;
 * every journey that sets a grid cell does it here. The click is the reader's: a focus given by a
 * call alone, into a cell while the table remembers another, is given back to the remembered one by
 * the table (it is one tab stop), and the Delete of `clear()` would land there. */
async function typed(cell: Locator, text: string): Promise<void> {
  await cell.click();
  await cell.clear();
  await cell.pressSequentially(text);
}

/** Controller's MapA made a 16 by 16 map over 0, 10, ..., 150 on both axes: the shape whose row
 * labels are every digit's first character, which no fixture has. Its cells and both axes'
 * breakpoints are written as raw counts, which a sint8 map and a uint8 and a uint16 axis hold.
 * Each cell holds 100 counts, a number no digit typed alone spells: a cell typed back to the value
 * its file holds sets nothing. */
function bigMapA(directory: string): void {
  const path = join(directory, CONTROLLER);
  const data = JSON.parse(readFileSync(path, "utf8"));
  const steps = Array.from({ length: 16 }, (_, index) => index * 10);
  const definition = (name: string) =>
    data.component.interface.find(
      (declaration: { definition: { name: string } }) => declaration.definition.name === name,
    ).definition;
  definition("AxisA").size = 16;
  definition("AxisA").init = steps;
  definition("AxisB").size = 16;
  definition("AxisB").init = steps;
  definition("MapA").init = steps.map(() => steps.map(() => 100));
  writeFileSync(path, `${JSON.stringify(data, null, 2)}\n`, "utf8");
}

/** Numbers wider than a field of a fixed width would show: BlockA made a uint32 block of four
 * holding numbers of nine, ten, two and seven digits; ValueD a float64 block of three whose numbers
 * are spelled in fifteen, eleven and nine characters; and MapA counted in steps of 0.125 %, its
 * first cell 83 counts, which reads 10.375 %. Each file rewritten whole, as `bigMapA` rewrites its
 * own. */
function wideNumbers(directory: string): void {
  const definition = (file: string, name: string, change: (definition: Definition) => void) => {
    const path = join(directory, file);
    const data = JSON.parse(readFileSync(path, "utf8"));
    change(
      data.component.interface.find(
        (declaration: { definition: { name: string } }) => declaration.definition.name === name,
      ).definition,
    );
    writeFileSync(path, `${JSON.stringify(data, null, 2)}\n`, "utf8");
  };
  definition(USER_INTERFACE, "BlockA", (block) => {
    block.datatype = "uint32";
    block.dimensions = [4];
    block.init = [123456789, 4000000000, 42, 1000000];
  });
  definition(SENSOR_HUB, "ValueD", (block) => {
    block.datatype = "float64";
    block.dimensions = [3];
    block.init = [0.1234567890123, 1234567.125, -0.000001];
  });
  definition(CONTROLLER, "MapA", (map) => {
    map.conversion = { factor: 0.125 };
    const first = (map.init as number[][])[0];
    if (first === undefined) throw new Error(`${CONTROLLER} states no row of MapA`);
    first[0] = 83;
  });
}

/** A declaration's definition as `wideNumbers` and `curveOfThree` change it: only the keys they
 * write. */
interface Definition {
  datatype?: string;
  dimensions?: number[];
  conversion?: { factor: number };
  size?: number;
  init?: unknown;
}

/** CurveA made a curve of three: AxisA given three breakpoints, 0, 3200 and 6400, where Controller
 * produces it and where UserInterface reads it, and the values of CurveA and of MapA, which is laid
 * against AxisA too, cut to three a row. Each file rewritten whole, as `bigMapA` rewrites its own. */
function curveOfThree(directory: string): void {
  const rewrite = (file: string, change: (definition: (name: string) => Definition) => void) => {
    const path = join(directory, file);
    const data = JSON.parse(readFileSync(path, "utf8"));
    change(
      (name) =>
        data.component.interface.find(
          (declaration: { definition: { name: string } }) => declaration.definition.name === name,
        ).definition,
    );
    writeFileSync(path, `${JSON.stringify(data, null, 2)}\n`, "utf8");
  };
  rewrite(CONTROLLER, (definition) => {
    definition("AxisA").size = 3;
    definition("AxisA").init = [0, 3200, 6400];
    definition("CurveA").init = [1200, 900, 800];
    definition("MapA").init = (definition("MapA").init as number[][]).map((row) => row.slice(0, 3));
  });
  rewrite(USER_INTERFACE, (definition) => {
    definition("AxisA").size = 3;
  });
}

/** SensorHub's ValueD made a float64 block of three written `[1.0, 2.5, 3.0]`: numbers spelled as
 * the page never spells one, which reads them as 1, 2.5 and 3. Replaced in the text, so that the
 * file keeps those spellings. */
function spelledValueD(directory: string): void {
  const path = join(directory, SENSOR_HUB);
  const changed = replaced(
    path,
    readFileSync(path, "utf8"),
    /("datatype": )"uint16"([\s\S]*?"dimensions": )\[\s*8\s*\]/,
    '$1"float64"$2[3],\n          "init": [1.0, 2.5, 3.0]',
    "ValueD",
  );
  writeFileSync(path, changed, "utf8");
}

/** SensorHub's ValueD made a block of `datatype` under `conversion`, holding `init`, its file
 * rewritten whole, as `wideNumbers` rewrites its own. */
function valueDOf(
  datatype: string,
  conversion: Record<string, unknown>,
  init: number[],
): (directory: string) => void {
  return (directory) => {
    const path = join(directory, SENSOR_HUB);
    const data = JSON.parse(readFileSync(path, "utf8"));
    const definition = data.component.interface.find(
      (declaration: { definition: { name: string } }) => declaration.definition.name === "ValueD",
    ).definition;
    definition.datatype = datatype;
    definition.conversion = conversion;
    definition.dimensions = [init.length];
    definition.init = init;
    writeFileSync(path, `${JSON.stringify(data, null, 2)}\n`, "utf8");
  };
}

/** Controller's AxisA stating three of its six breakpoints, CurveA, laid against it, two of its
 * six values, and MapA two of its four rows: each changed where it stands, within its own
 * declaration, so the file keeps its layout. */
function shortCurveA(directory: string): void {
  const path = join(directory, CONTROLLER);
  const axis = replaced(
    path,
    readFileSync(path, "utf8"),
    '"init": [0, 3200, 6400, 12800, 19200, 32000],',
    '"init": [0, 3200, 6400],',
    "AxisA",
  );
  const curve = replaced(
    path,
    axis,
    '"init": [1200, 900, 800, 750, 700, 650],',
    '"init": [1200, 900],',
    "CurveA",
  );
  const map = replaced(
    path,
    curve,
    /(\[18, 22, 26, 28, 30, 28\]),\s*\[12, 16, 20, 22, 24, 22\],\s*\[6, 10, 14, 16, 18, 16\]/,
    "$1",
    "MapA",
  );
  writeFileSync(path, map, "utf8");
}

/** Each field of `grid` whose number runs past its edge, by its label and what it holds: a field
 * holding more than it shows scrolls wider than it is. */
function cutFields(grid: Locator): Promise<string[]> {
  return grid
    .getByRole("textbox")
    .evaluateAll((fields) =>
      (fields as HTMLInputElement[])
        .filter((field) => field.scrollWidth > field.clientWidth)
        .map((field) => `${field.getAttribute("aria-label")}: ${field.value}`),
    );
}

/** UserInterface's reading of ValueB made a second producing declaration of it, beside
 * SensorHub's. */
function producedTwice(directory: string): void {
  const path = join(directory, USER_INTERFACE);
  const text = readFileSync(path, "utf8");
  const changed = text.replace(
    /"scope": "input",(\s*"definition": \{\s*"name": "ValueB")/,
    '"scope": "output",$1',
  );
  if (changed === text) throw new Error(`${USER_INTERFACE} reads no ValueB`);
  writeFileSync(path, changed, "utf8");
}

test("a curve is read against its axis, raw and physical", async ({ page, gui }) => {
  await openValues(page, gui.address, "CurveA");

  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  // The grid's labels: `AxisA (Hz)` over the breakpoints, `CurveA (ms)` beside the values - the
  // header converting by the axis's rule and the values by the object's, which is the one thing
  // that says which unit belongs to which edge.
  await expect(grid.getByRole("columnheader")).toHaveText([
    "AxisA (Hz)",
    "0",
    "800",
    "1600",
    "3200",
    "4800",
    "8000",
  ]);
  await expect(grid.getByRole("rowheader")).toHaveText(["CurveA (ms)"]);
  await expectRow(grid, ["12", "9", "8", "7.5", "7", "6.5"]);

  await page.getByRole("button", { name: "Raw" }).click();
  // The same two labels, without their units: these readings are counts, and `(Hz)` over
  // `0, 3200, 6400` or `(ms)` beside `1200, 900, 800` would be a label the numbers contradict.
  await expect(grid.getByRole("columnheader")).toHaveText([
    "AxisA",
    "0",
    "3200",
    "6400",
    "12800",
    "19200",
    "32000",
  ]);
  await expect(grid.getByRole("rowheader")).toHaveText(["CurveA"]);
  await expectRow(grid, ["1200", "900", "800", "750", "700", "650"]);
});

// The plot's own journey: `valuePlot.test.ts` calls `plotted()` straight, and a Ladle story
// renders it, but neither drives a served reply through a browser - so neither can tell a
// `<polyline>` built from `reply.rows` apart from one that only looks like it was.
test("a curve is drawn from the numbers it holds", async ({ page, gui }) => {
  await openValues(page, gui.address, "CurveA");

  // `role="img"`'s own name drops "(Hz)" and "(ms)" in Raw the way the grid's own headers do, so
  // matching the fragment both keep - "plotted against AxisA" - is what this locator survives the
  // toggle below on, without re-querying the page.
  const plot = page.getByRole("img", { name: "plotted against AxisA" });
  const polyline = plot.locator("polyline");
  // Read once off this served copy of examples/demo and pinned literally, not recomputed from
  // BOX and AxisA's own breakpoints: a test that repeats valuePlot.ts's own arithmetic passes
  // even where both share the same mistake. The first pair sits at x = 56 - BOX.left itself -
  // because AxisA's first breakpoint (0 Hz) is the lowest of its six; the last at x = 624 -
  // BOX.width (640) less BOX.right (16), not BOX.width itself - because AxisA's last (8000 Hz)
  // is the highest. Between them, the six y's place CurveA's own 12, 9, 8, 7.5, 7, 6.5 ms.
  const physicalPoints =
    "56,15.454545454545467 112.80000000000001,96.77685950413223 " +
    "169.60000000000002,123.88429752066115 283.20000000000005,137.43801652892563 " +
    "396.8,150.99173553719007 624,164.54545454545453";
  await expect(polyline).toHaveAttribute("points", physicalPoints);
  await expect(plot.locator(".values-plot-tick")).toHaveText([
    "0",
    "800",
    "1600",
    "3200",
    "4800",
    "8000",
  ]);
  await expect(plot.locator(".values-plot-side")).toHaveText(["12", "6.5"]);
  // Beside the frame, right-aligned to it: a long figure grows away from the markers, never over
  // the first of them.
  const readings = await plot
    .locator(".values-plot-side")
    .evaluateAll((nodes) => nodes.map((node) => node.getBoundingClientRect().right));
  const marker = await plot.locator("circle").first().boundingBox();
  for (const right of readings) expect(right).toBeLessThan(marker?.x ?? 0);

  await page.getByRole("button", { name: "Raw" }).click();
  // What the toggle actually redraws, in text a reader can see: AxisA's own ticks (its raw
  // breakpoints rather than what its conversion makes of them) and the two side readings (the
  // greatest and least of CurveA's own raw counts rather than of what its conversion makes of them).
  //
  // The polyline's own `points` are deliberately not re-asserted here. The plot scales to its own
  // range (`rangeOf`, `placed` in valuePlot.ts), so the same six numbers in a different unit are
  // the same shape: low, high and every value between them move by the same factor, and a
  // coordinate is placed by the ratio between them, which that factor cancels out of. Reading
  // `points` again after this toggle, on this served page, does turn up a change - but only in
  // the thirteenth decimal of two of the six y's, from CurveA's own 0.01 conversion factor not
  // being an exact binary fraction the way AxisA's 0.25 is (which is why every x above is
  // bit-for-bit identical either way). That is real, but it is not what this toggle is for, and a
  // test asserting it would be asserting rounding noise rather than the picture.
  await expect(plot.locator(".values-plot-tick")).toHaveText([
    "0",
    "3200",
    "6400",
    "12800",
    "19200",
    "32000",
  ]);
  await expect(plot.locator(".values-plot-side")).toHaveText(["1200", "650"]);
});

test("a cell changed is written to the producer's file", async ({ page, gui }) => {
  await openValues(page, gui.address, "CurveA");

  await typed(page.getByRole("textbox", { name: "element 3" }), "7.5");
  await expect(page.getByText("Sets element 3 of CurveA to 7.5 ms")).toBeVisible();
  // Named before Show changes is opened, as every sibling write path already does: an object's
  // numbers live in its producer's file, which the reader is not always looking at.
  await expect(page.getByText("Changes 1 file: controller.ddd.json")).toBeVisible();
  await page.getByRole("button", { name: "Show changes" }).click();
  await expect(page.getByText('"init": [1200, 900, 750, 750, 700, 650],')).toBeVisible();

  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => readFileSync(join(gui.directory, CONTROLLER), "utf8"))
    .toContain('"init": [1200, 900, 750, 750, 700, 650]');
});

/** Whether the page has taken in the analysis of its own edit and stood on it for the last thirty
 * frames watched - half a second at sixty frames a second: in each, it offers to undo the edit,
 * which only a state from after the edit does, and says nothing is updating, which with such a
 * state it says once the analysis including the edit has come. Not whether it was seen to say
 * "Updating the findings…" first: that can come and go between two frames (below). */
function settledAfterTheEdit(frames: readonly Frame[]): boolean {
  const last = frames.slice(-30);
  return last.length === 30 && last.every(([, updating, offered]) => offered && !updating);
}

// An edit is answered once written and analysed after, and `GET /api/values` answers what the last
// analysis read - for one analysis after an Apply it still answers the value from before, as though
// the Apply had failed. The grid holds what it wrote meanwhile. Waited on as a reader sees it,
// frame by frame: element 3 reads 7.5 from Apply on - while the grid says its findings are
// updating, and after - and never the 8 it was. With the hold taken out, element 3 would read 8
// again in frames painted while the note stands. The wait is for the analysis to have come, not for
// the note to have been seen: the edit's analysis can land within a few milliseconds, the note
// standing between two frames, and no frame painting it.
test("a value applied in the grid shows at once, and stays while its findings update", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "CurveA");
  const cell = page.getByRole("textbox", { name: "element 3" });
  await expect(cell).toHaveValue("8");
  await typed(cell, "7.5");
  await expect(page.getByText("Sets element 3 of CurveA to 7.5 ms")).toBeVisible();

  await watchFrames(page, "element 3", "element 3 of CurveA");
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(async () => settledAfterTheEdit(await framesWatched(page)), {
      timeout: CHANGE_ANALYSIS_WAIT_MS,
    })
    .toBe(true);
  const read = new Set((await framesWatched(page)).map(([value]) => value));
  expect(read).toEqual(new Set(["7.5"]));
});

test("a reader's page names the producer's file, not its own", async ({ page, gui }) => {
  // An example: ValueB on Controller is an `input`, its numbers live in SensorHub, and the preview
  // names sensor_hub.ddd.json. Nothing is applied here - the sentence before Apply is the whole
  // subject.
  const before = readFileSync(join(gui.directory, SENSOR_HUB));
  await openValues(page, gui.address, "ValueB");

  await typed(page.getByRole("textbox", { name: "element 1" }), "1");
  await expect(page.getByText("Sets element 1 of ValueB to 1 V")).toBeVisible();
  await expect(page.getByText("Changes 1 file: sensor_hub.ddd.json")).toBeVisible();
  expect(readFileSync(join(gui.directory, SENSOR_HUB)).equals(before)).toBe(true);
});

test("a map's cell names its row and its column", async ({ page, gui }) => {
  await openValues(page, gui.address, "MapA");

  const grid = page.getByRole("grid", { name: "Values of MapA" });
  await expect(grid.getByRole("rowheader")).toHaveText(["0", "30", "70", "100"]);
  // A map's labels: AxisB (%) down the side, in the corner above its own readings, and AxisA (Hz)
  // across the top, above the columns it lays them against.
  await expect(grid.getByRole("columnheader").first()).toHaveText("AxisB (%)");
  await expect(page.getByText("AxisA (Hz) →")).toBeVisible();

  await page.getByRole("button", { name: "Raw" }).click();
  await expect(page.getByText("AxisA →")).toBeVisible();
  await typed(page.getByRole("textbox", { name: "element 2, 4" }), "50");
  await expect(page.getByText("Sets element 2, 4 of MapA to 50")).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();

  await expect.poll(() => definitionOf(gui.directory, CONTROLLER, "MapA").init[1][3]).toBe(50);
});

// A field cut its number from the right with no sign of it, under right aligned digits: 123456789
// read 123456 and 4000000000 read 400000, each a smaller number than the one it held.
test("a cell's field shows the whole number it holds, and the whole of what is typed into it", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", wideNumbers);
  for (const [variable, component, values] of [
    ["BlockA", "UserInterface", ["123456789", "4000000000", "42", "1000000"]],
    ["ValueD", "SensorHub", ["0.1234567890123", "1234567.125", "-0.000001"]],
  ] as const) {
    await openValues(page, gui.address, variable, component);
    const grid = page.getByRole("grid", { name: `Values of ${variable}` });
    await expectRow(grid, values);
    await expect.poll(() => cutFields(grid)).toEqual([]);
  }

  await openValues(page, gui.address, "MapA");
  const map = page.getByRole("grid", { name: "Values of MapA" });
  await expect(map.getByRole("textbox", { name: "element 1, 1" })).toHaveValue("10.375");
  await expect.poll(() => cutFields(map)).toEqual([]);
  // A number typed into a field is shown whole while it is typed: -83 counts, past the field's
  // own 2.75.
  const cell = map.getByRole("textbox", { name: "element 2, 2" });
  await typed(cell, "-10.375");
  await expect(cell).toHaveValue("-10.375");
  await expect(page.getByText("Sets element 2, 2 of MapA to -10.375 %")).toBeVisible();
  await expect.poll(() => cutFields(map)).toEqual([]);
});

// The offer a typed cell makes is held at the window's foot while it is drawn: under the grid and
// its plot, it would stand past the bottom of the window for a map, with nothing in view saying a
// value is waiting to be applied.
/** A typed cell's plan on its way: the offer says so where its consequence will stand, and says the
 * consequence once the plan has come. Every plan is held until then: each key typed asks again, the
 * first at once. */
test("a cell typed says it is planning while its plan is on its way", async ({ page, gui }) => {
  await openValues(page, gui.address, "MapA");
  const offer = page.getByRole("region", { name: "Set the cell" });
  const release = await held(page, "/api/value-plan", { every: true });
  try {
    await typed(page.getByRole("textbox", { name: "element 2, 4" }), "50");
    await expect(offer.getByText("Planning…", { exact: true })).toBeVisible();
  } finally {
    release();
  }
  await expect(
    offer.getByText(/^Sets element 2, 4 of MapA to 50 %\. Changes 1 file: /),
  ).toBeVisible();
  await expect(offer.getByText("Planning…")).toHaveCount(0);
});

test("the sentence, Show changes and Apply a typed map cell offers are in view", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "MapA");
  await typed(page.getByRole("textbox", { name: "element 2, 4" }), "50");
  const offer = page.getByRole("region", { name: "Set the cell" });
  await expect(offer.getByText("Sets element 2, 4 of MapA to 50 %")).toBeInViewport({ ratio: 1 });
  await expect(offer.getByRole("button", { name: "Show changes" })).toBeInViewport({ ratio: 1 });
  await expect(offer.getByRole("button", { name: "Apply to 1 file" })).toBeInViewport({
    ratio: 1,
  });
});

test("the offer of a cell typed near the top of a 16 by 16 map is in view at 1280 by 800", async ({
  page,
  copiedGui,
}) => {
  // The grid alone is taller than the window: an offer drawn above the plot would still be below
  // the window's edge.
  await page.setViewportSize({ width: 1280, height: 800 });
  const gui = await copiedGui("demo", bigMapA);
  await openValues(page, gui.address, "MapA");
  const cell = page.getByRole("textbox", { name: "element 2, 3" });
  await typed(cell, "5");
  const offer = page.getByRole("region", { name: "Set the cell" });
  await expect(offer.getByText("Sets element 2, 3 of MapA to 5 %")).toBeInViewport({ ratio: 1 });
  const show = offer.getByRole("button", { name: "Show changes" });
  await expect(show).toBeInViewport({ ratio: 1 });
  const apply = offer.getByRole("button", { name: "Apply to 1 file" });
  await expect(apply).toBeInViewport({ ratio: 1 });
  await expect(cell).toBeInViewport({ ratio: 1 });
  // The lines it would change, opened, leave Apply where it is.
  await show.click();
  await expect(offer.locator(".hunk")).toHaveCount(1);
  await expect(apply).toBeInViewport({ ratio: 1 });
});

/** How far `field`'s foot stands above `offer`'s top, in pixels: below zero where the offer, held
 * at the window's foot, covers it. */
async function clearOf(field: Locator, offer: Locator): Promise<number> {
  const foot = await field.evaluate((node) => node.getBoundingClientRect().bottom);
  return (await offer.evaluate((node) => node.getBoundingClientRect().top)) - foot;
}

test("a cell typed into at the window's foot is not left under the offer it makes", async ({
  page,
  copiedGui,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const gui = await copiedGui("demo", bigMapA);
  await openValues(page, gui.address, "MapA");
  const cell = page.getByRole("textbox", { name: "element 14, 2" });
  // The field's foot 10px above the window's.
  await cell.evaluate((field) =>
    window.scrollBy(0, field.getBoundingClientRect().bottom - window.innerHeight + 10),
  );
  await typed(cell, "5");
  const offer = page.getByRole("region", { name: "Set the cell" });
  await expect(offer.getByText("Sets element 14, 2 of MapA to 5 %")).toBeInViewport({ ratio: 1 });
  await expect(cell).toBeInViewport({ ratio: 1 });
  // What was typed stays in sight: the field's foot is above the offer's top.
  await expect.poll(() => clearOf(cell, offer)).toBeGreaterThanOrEqual(0);
  await page.keyboard.press("1");
  await expect(offer.getByText("Sets element 14, 2 of MapA to 51 %")).toBeVisible();
  await expect(cell).toBeFocused();
  // And a field the focus is moved to by a key, under the offer, comes out from under it too.
  await page.keyboard.press("ArrowDown");
  const next = page.getByRole("textbox", { name: "element 15, 2" });
  await expect(next).toBeFocused();
  await expect.poll(() => clearOf(next, offer)).toBeGreaterThanOrEqual(0);
});

test("a field a key moves the focus to far below the window is not left under the offer", async ({
  page,
  copiedGui,
}) => {
  // Ctrl+End and PageDown move the focus to a field below the window, which the table scrolls into
  // view once the field has taken the focus: Ctrl+End's to the window's foot, where the offer is
  // held (`marginBelow`).
  await page.setViewportSize({ width: 1280, height: 800 });
  const gui = await copiedGui("demo", bigMapA);
  await openValues(page, gui.address, "MapA");
  await page.getByRole("button", { name: "Raw" }).click();
  const first = page.getByRole("textbox", { name: "element 1, 1", exact: true });
  await typed(first, "5");
  const offer = page.getByRole("region", { name: "Set the cell" });
  await expect(offer.getByText("Sets element 1, 1 of MapA to 5")).toBeVisible();

  await page.keyboard.press("Control+End");
  const last = page.getByRole("textbox", { name: "element 16, 16", exact: true });
  await expect(last).toBeFocused();
  await expect.poll(() => clearOf(last, offer)).toBeGreaterThanOrEqual(0);

  // PageDown from the first row: the grid's last row, in the same column.
  await first.click();
  await expect(first).toBeFocused();
  await page.keyboard.press("PageDown");
  const down = page.getByRole("textbox", { name: "element 16, 1", exact: true });
  await expect(down).toBeFocused();
  await expect.poll(() => clearOf(down, offer)).toBeGreaterThanOrEqual(0);
});

test("an offer whose changes run past the window's height keeps its sentence and Apply in view", async ({
  page,
  copiedGui,
}) => {
  // `bigMapA` writes each of the map's 256 counts on a line of its own, and a pasted table is
  // written as rows: the lines it would change run thousands of pixels down. They scroll within
  // the offer, which keeps to the window it is held in.
  await page.setViewportSize({ width: 1280, height: 800 });
  const gui = await copiedGui("demo", bigMapA);
  await openValues(page, gui.address, "MapA");
  await page.getByRole("button", { name: "Raw" }).click();
  const rows = Array.from({ length: 16 }, (_, row) =>
    Array.from({ length: 16 }, (_, column) => String((row + column) % 64)).join("\t"),
  );
  await paste(page, rows.join("\n"));
  const offer = page.getByRole("region", { name: "Replace the values" });
  const sentence = offer.getByText("Replaces every value of MapA");
  await expect(sentence).toBeInViewport({ ratio: 1 });
  await offer.getByRole("button", { name: "Show changes" }).click();
  await expect(offer.getByRole("button", { name: "Hide changes" })).toBeVisible();
  await expect(sentence).toBeInViewport({ ratio: 1 });
  await expect(offer.getByRole("button", { name: "Apply to 1 file" })).toBeInViewport({ ratio: 1 });
});

test("a number typed key by key into a map's cell reaches the cell, not the table's type-to-find", async ({
  page,
  gui,
}) => {
  // MapA's row headers are 0, 30, 70 and 100, all of them digits: a key of a number typed into a
  // cell must not look for a row labelled with it, move the focus there and never reach the cell.
  await openValues(page, gui.address, "MapA");
  const cell = page.getByRole("textbox", { name: "element 1, 2" });
  const grid = page.getByRole("grid", { name: "Values of MapA" });

  await typed(cell, "20");
  await expect(cell).toHaveValue("20");
  await expect(cell).toBeFocused();
  await expect(page.getByText("Sets element 1, 2 of MapA to 20 %")).toBeVisible();

  // MapA's resolution is 0.5 %: the cell keeps what was typed, and the plan the number it can
  // hold.
  await typed(cell, "5.1");
  await expect(cell).toHaveValue("5.1");
  await expect(cell).toBeFocused();
  await expect(page.getByText("Sets element 1, 2 of MapA to 5 %")).toBeVisible();

  // The row headers read 0, 30, 70, 100 again at the end: nothing but the cell was typed into.
  await expect(grid.getByRole("rowheader")).toHaveText(["0", "30", "70", "100"]);

  // The cell stays typed, beside the next one typed: typed back to its own 12 %, it sets
  // nothing, and the Raw cell below is planned alone.
  await typed(cell, "12");
  await page.getByRole("button", { name: "Raw" }).click();
  const raw = page.getByRole("textbox", { name: "element 2, 4" });
  await typed(raw, "50");
  await expect(raw).toHaveValue("50");
  await expect(raw).toBeFocused();
  await expect(page.getByText("Sets element 2, 4 of MapA to 50")).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect.poll(() => definitionOf(gui.directory, CONTROLLER, "MapA").init[1][3]).toBe(50);
});

test("every digit typed into a cell of a 16 by 16 map enters the cell", async ({
  page,
  copiedGui,
}) => {
  // Its row labels run 0, 10, ..., 150: every digit starts one, so each of them jumped.
  const gui = await copiedGui("demo", bigMapA);
  await openValues(page, gui.address, "MapA");
  await page.getByRole("button", { name: "Raw" }).click();
  const cell = page.getByRole("textbox", { name: "element 3, 4" });
  await expect(
    page.getByRole("grid", { name: "Values of MapA" }).getByRole("rowheader"),
  ).toHaveCount(16);

  for (const digit of "0123456789") {
    await typed(cell, digit);
    await expect(cell).toHaveValue(digit);
    await expect(cell).toBeFocused();
    await expect(page.getByText(`Sets element 3, 4 of MapA to ${digit}`)).toBeVisible();
  }
  await typed(cell, "127");
  await expect(cell).toHaveValue("127");
  await expect(page.getByText("Sets element 3, 4 of MapA to 127")).toBeVisible();
});

test("a cell's field keeps the focus the first time it takes it, and a cell cleared at once is typed into", async ({
  page,
  gui,
}) => {
  // The first time a field of the grid took the focus, with no row of the table yet focused,
  // React Aria's collection moved the focus on to the first row a few milliseconds later, and a
  // Delete landing after that emptied nothing: a number typed over the cell's own was typed in
  // front of it. Nothing waits here between the grid appearing and the keys.
  await openValues(page, gui.address, "MapA");
  const cell = page.getByRole("textbox", { name: "element 1, 2" });
  await cell.focus();
  // Two frames: the move was made by the render after the focus, well inside them.
  await page.evaluate(
    () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
  );
  await expect(cell).toBeFocused();

  await typed(cell, "20");
  await expect(cell).toHaveValue("20");
  await expect(cell).toBeFocused();
  await expect(page.getByText("Sets element 1, 2 of MapA to 20 %")).toBeVisible();
});

test("an arrow pressed in a cell's field moves to the neighbouring cell's field", async ({
  page,
  gui,
}) => {
  // The grid's own keyboard navigation starts from the cell the focus is in, whether the focus
  // was put there by a click or by a key: never from the first row.
  await openValues(page, gui.address, "MapA");
  const field = (row: number, column: number) =>
    page.getByRole("textbox", { name: `element ${row}, ${column}` });
  const moves = [
    ["ArrowRight", 2, 3],
    ["ArrowLeft", 2, 1],
    ["ArrowUp", 1, 2],
    ["ArrowDown", 3, 2],
  ] as const;
  for (const [key, row, column] of moves) {
    await field(2, 2).click();
    await expect(field(2, 2)).toBeFocused();
    await field(2, 2).press(key);
    await expect(field(row, column)).toBeFocused();
  }
});

test("a field focused by a call on a fresh grid keeps the focus, and an arrow moves on from it", async ({
  page,
  gui,
}) => {
  // A fresh grid holds no focused cell, and a focus a call gives is not a click: the table must not
  // move it to the first row. The field is the cell the arrows start from.
  await openValues(page, gui.address, "MapA");
  const field = (row: number, column: number) =>
    page.getByRole("textbox", { name: `element ${row}, ${column}` });
  await field(3, 3).focus();
  await page.evaluate(
    () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
  );
  await expect(field(3, 3)).toBeFocused();
  await field(3, 3).press("ArrowDown");
  await expect(field(4, 3)).toBeFocused();
});

test("Tab out of a field and Shift+Tab back return to the cell being edited", async ({
  page,
  gui,
}) => {
  // The table is one tab stop: the focus comes back to the cell it held last, with what was
  // typed in it, and the number goes on from there.
  await openValues(page, gui.address, "MapA");
  const field = (row: number, column: number) =>
    page.getByRole("textbox", { name: `element ${row}, ${column}` });
  await field(2, 2).click();
  await typed(field(2, 2), "5");
  await expect(page.getByText("Sets element 2, 2 of MapA to 5 %")).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(field(2, 2)).not.toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(field(2, 2)).toBeFocused();
  await page.keyboard.press("9");
  await expect(field(2, 2)).toHaveValue("59");
  await expect(page.getByText("Sets element 2, 2 of MapA to 59 %")).toBeVisible();
});

test("Tab out of a field of a big map does not scroll the page", async ({ page, copiedGui }) => {
  // The table's own scrolling follows its focused cell, which Tab must leave where it was.
  const gui = await copiedGui("demo", bigMapA);
  await openValues(page, gui.address, "MapA");
  await page.getByRole("button", { name: "Raw" }).click();
  const field = page.getByRole("textbox", { name: "element 1, 1", exact: true });
  await field.click();
  await expect(field).toBeFocused();
  const scrolled = () => page.evaluate(() => [window.scrollX, window.scrollY]);
  expect(await scrolled()).toEqual([0, 0]);
  await page.keyboard.press("Tab");
  await expect(field).not.toBeFocused();
  // Two frames: the table scrolls to its focused cell in the render after the focus.
  await page.evaluate(
    () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
  );
  expect(await scrolled()).toEqual([0, 0]);
});

test("a field focused by no click and no Tab, while the grid holds another cell, keeps the focus and takes the keys", async ({
  page,
  gui,
}) => {
  // A screen reader or voice control moves the focus to the field it names, as a call does, and the
  // keys the reader pressed last were its own. Tab enters the table at the cell it holds, the table
  // being one stop for Tab; any other focus lands on the field it names.
  await openValues(page, gui.address, "MapA");
  const field = (row: number, column: number) =>
    page.getByRole("textbox", { name: `element ${row}, ${column}` });
  await field(1, 1).click();
  await expect(field(1, 1)).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(field(1, 1)).not.toBeFocused();
  await field(3, 3).focus();
  await page.evaluate(
    () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
  );
  await expect(field(3, 3)).toBeFocused();
  await typed(field(3, 3), "7");
  await expect(field(3, 3)).toHaveValue("7");
  await expect(page.getByText("Sets element 3, 3 of MapA to 7")).toBeVisible();
  // Tab still leaves the table, and Shift+Tab comes back to the cell it holds: this one now.
  await page.keyboard.press("Tab");
  await expect(field(3, 3)).not.toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(field(3, 3)).toBeFocused();
});

test("a click into a field after the focus left the grid keeps the focus in that field", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "MapA");
  const field = (row: number, column: number) =>
    page.getByRole("textbox", { name: `element ${row}, ${column}` });
  await field(1, 1).click();
  await expect(field(1, 1)).toBeFocused();
  await page.getByRole("button", { name: "Raw" }).click();
  await expect(page.getByRole("button", { name: "Raw" })).toBeFocused();
  await field(3, 3).click();
  // Two frames: the grid's own refocusing of the cell it last had focused comes within them.
  await page.evaluate(
    () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
  );
  await expect(field(3, 3)).toBeFocused();
  await typed(field(3, 3), "7");
  await expect(field(3, 3)).toHaveValue("7");
  await expect(page.getByText("Sets element 3, 3 of MapA to 7")).toBeVisible();
});

test("a physical value no raw count represents shows what was stored", async ({ page, gui }) => {
  await openValues(page, gui.address, "CurveA");

  // Element 2, whose own 9 ms 12.004 is not: element 1 holds the 1200 counts it comes to already,
  // and a cell typed back to its file's value sets nothing.
  await typed(page.getByRole("textbox", { name: "element 2" }), "12.004");
  await expect(page.getByText("Sets element 2 of CurveA to 12 ms")).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();

  await expect(page.getByRole("textbox", { name: "element 2" })).toHaveValue("12");
  await expect.poll(() => definitionOf(gui.directory, CONTROLLER, "CurveA").init[1]).toBe(1200);
});

test("a value the datatype cannot hold is refused, and nothing is written", async ({
  page,
  gui,
}) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "CurveA");
  await page.getByRole("button", { name: "Raw" }).click();

  // Not a number in decimal notation first, which every field refuses in one sentence before it
  // asks the server anything: read by `Number`, `0x10` would be 16, and the cell would plan it.
  await typed(page.getByRole("textbox", { name: "element 1" }), "0x10");
  await expect(page.getByText("'0x10' is not a number in decimal notation")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);

  await typed(page.getByRole("textbox", { name: "element 1" }), "70000");
  await expect(page.getByText("70000 does not fit into uint16 (0 .. 65535)")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);

  expect(readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
});

// An axis whose points rise keeps them rising. AxisB's are 0, 60, 140 and 200 in raw counts; a
// third point of 50 would stand below the second, and the cell is refused in the sentence
// `ddd check` reports such points in, while one between its neighbours is offered.
test("a value that would leave an axis's points falling is refused, and nothing is written", async ({
  page,
  gui,
}) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "AxisB");
  await page.getByRole("button", { name: "Raw" }).click();
  const offer = page.getByRole("region", { name: "Set the cell" });

  await typed(page.getByRole("textbox", { name: "element 3" }), "50");
  await expect(offer.getByRole("status")).toHaveText(
    "the points of axis 'AxisB' do not rise strictly: [1] is 60 and [2] is 50",
  );
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);
  expect(readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);

  await typed(page.getByRole("textbox", { name: "element 3" }), "100");
  await expect(offer.getByRole("status")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Apply to 1 file" })).toBeVisible();
});

// Past 2^53 a double, the number the page holds, no longer holds every whole number, so the grid
// must not read and plan from one: a uint64 block whose file holds 9007199254740993 and
// 18446744073709551615 would come over the wire as 9007199254740992 and 18446744073709551616 and be
// drawn so, and a number typed or pasted past 2^53 would be planned, and written, as the double
// nearest it.

const PAST_2_53 = "is past 2^53, where the page cannot hold every whole number exactly";

test("a block holding a whole number past 2^53 says the grid cannot show it, and draws no number of it", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", bigBlockA("[9007199254740993, 18446744073709551615]"));
  await openValues(page, gui.address, "BlockA", "UserInterface");

  await expect(page.getByRole("heading", { name: "BlockA", level: 1 })).toBeVisible();
  // Drawn with the heading, from the same answer: no cell holds a number nobody wrote.
  await expect(page.getByRole("textbox", { name: /^element / })).toHaveCount(0);
  await expect(
    page.getByText(
      "'BlockA' holds a whole number at or past ±2^53, where the page cannot hold every whole " +
        "number exactly, so the grid cannot show it",
      { exact: true },
    ),
  ).toBeVisible();
  await expect(page.getByRole("grid", { name: "Values of BlockA" })).toHaveCount(0);
  await expect(page.getByRole("img", { name: /plotted against/ })).toHaveCount(0);
  await expect(page.getByText(/^Paste /)).toHaveCount(0);
  // Nor does the line above it print the double of the most a uint64 holds, which none holds.
  await expect(
    page.getByText("value_block · uint64 · no unit · identity · 0 … 18446744073709551615", {
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.getByText("18446744073709552000")).toHaveCount(0);

  // Nor does it take a paste, as a grid with no file to write into takes none: a block of the
  // wrong shape, which a grid it took would refuse in the same event, plans and says nothing.
  await paste(page, "1\t2\t3", page.getByRole("heading", { name: "BlockA", level: 1 }));
  await expect(page.getByRole("region", { name: "Replace the values" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);
});

test("a whole number past 2^53 typed or pasted into a uint64 block is refused, and one short of it is written as typed", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", bigBlockA("[1, 2]"));
  const path = join(gui.directory, USER_INTERFACE);
  const before = readFileSync(path);
  await openValues(page, gui.address, "BlockA", "UserInterface");
  const cell = page.getByRole("textbox", { name: "element 1" });
  const refused = page.getByRole("region", { name: "Set the cell" }).getByRole("status");
  const apply = page.getByRole("button", { name: /^Apply to/ });

  // 2^53 + 1, the most a uint64 holds, and 2^53 + 1 with a point and in an exponent: each refused
  // as it was typed, key by key, before anything is asked of the server.
  await expect(cell).toHaveValue("1");
  for (const text of [
    "9007199254740993",
    "18446744073709551615",
    "9007199254740993.0",
    "9.007199254740993e15",
  ]) {
    await typed(cell, text);
    await expect(refused).toHaveText(`'${text}' ${PAST_2_53}`);
    await expect(apply).toHaveCount(0);
  }
  // A 64 bit mask written in hex, whose bit 0 a double drops, is refused as no number in decimal
  // notation, before it is weighed at all.
  await typed(cell, "0x8000000000000001");
  await expect(refused).toHaveText("'0x8000000000000001' is not a number in decimal notation");
  await expect(apply).toHaveCount(0);
  // In raw, a fraction the page's double would drop is refused as one, not planned as the whole
  // number the double reads it as - in physical it is the conversion's to round.
  await page.getByRole("button", { name: "Raw" }).click();
  await typed(cell, "4503599627370496.5");
  await expect(refused).toHaveText(
    "'4503599627370496.5' is not a whole number, and the page cannot hold its fraction",
  );
  await expect(apply).toHaveCount(0);
  await page.getByRole("button", { name: "Physical" }).click();
  // 2^53 the page holds, and sends; the server cannot tell it from 2^53 + 1 rounded, and refuses
  // it to a 64 bit integer.
  await typed(cell, "9007199254740992");
  await expect(refused).toHaveText(
    "9007199254740992 is at or past 2^53, where the page cannot hold every whole number " +
      "exactly, so no uint64 is set to it here",
  );
  await expect(apply).toHaveCount(0);

  await paste(page, "9007199254740993\t9007199254740995");
  await expect(
    page.getByRole("region", { name: "Replace the values" }).getByRole("status"),
  ).toHaveText(`'9007199254740993' ${PAST_2_53}`);
  await expect(apply).toHaveCount(0);
  expect(readFileSync(path).equals(before)).toBe(true);

  await typed(cell, "9007199254740991");
  await expect(page.getByText("Sets element 1 of BlockA to 9007199254740991")).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect.poll(() => readFileSync(path, "utf8")).toMatch(/"init": \[9007199254740991, 2\]/);
});

// One rule for a comma, typed or pasted: a comma is a decimal point where it cannot group
// thousands, and one that could be either is asked about, with one press, the same for a cell typed
// into and a block pasted.

test("a decimal comma typed into a cell is read, and one that could be either is asked about with one press", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "CurveA");
  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  const cell = grid.getByRole("textbox", { name: "element 2" });
  const offer = page.getByRole("region", { name: "Set the cell" });

  // 7,25 ms groups no thousands: a decimal point, 725 counts.
  await typed(cell, "7,25");
  await expect(offer.getByText("Sets element 2 of CurveA to 7.25 ms")).toBeVisible();

  // 1,500 could be one and a half or fifteen hundred: refused, no Apply, and the two answers.
  await typed(cell, "1,500");
  await expect(offer.getByRole("status")).toHaveText(
    "the comma in '1,500' could be a decimal point or a thousands separator",
  );
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);
  await expect(offer.getByRole("button", { name: "A thousands separator: 1500" })).toBeVisible();
  await offer.getByRole("button", { name: "A decimal point: 1.5" }).click();
  await expect(offer.getByText("Sets element 2 of CurveA to 1.5 ms")).toBeVisible();
  await expect(offer.getByRole("status")).toHaveCount(0);
  await expect(cell).toHaveValue("1,500");

  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect.poll(() => definitionOf(gui.directory, CONTROLLER, "CurveA").init[1]).toBe(150);
});

test("a comma that could be either in a pasted block is asked about with the same press, and a comma locale's block is read", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "CurveA");
  const offer = page.getByRole("region", { name: "Replace the values" });

  // 0,120's leading 0 groups no thousands, so every comma of the block is a decimal point.
  await paste(page, "0,120\t1,250\t0,500\t1\t2\t3");
  await expect(offer.getByText("Replaces every value of CurveA")).toBeVisible();
  await page.getByRole("button", { name: "Show changes" }).click();
  await expect(offer.getByText(/12, 125, 50, 100, 200, 300/)).toBeVisible();

  // Nothing in this one says what its comma is.
  await paste(page, "1,200\t2\t3\t4\t5\t6");
  await expect(offer.getByRole("status")).toHaveText(
    "the comma in '1,200' could be a decimal point or a thousands separator",
  );
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);
  await offer.getByRole("button", { name: "A decimal point: 1.2" }).click();
  await expect(offer.getByRole("status")).toHaveCount(0);
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "CurveA").init)
    .toEqual([120, 200, 300, 400, 500, 600]);
});

test("a boolean takes 0 and 1 alone, in physical as in raw", async ({ page, gui }) => {
  // Both readings send 0.6 as typed, and the server refuses it in the same words: rounded in
  // physical, it would be stored as 1, where in raw the same 0.6 is refused.
  const before = readFileSync(join(gui.directory, SENSOR_HUB));
  await openValues(page, gui.address, "FlagA", "SensorHub");
  const cell = page.getByRole("textbox", { name: "the value" });
  const offer = page.getByRole("region", { name: "Set the cell" });
  await expect(cell).toHaveValue("0");

  await typed(cell, "0.6");
  await expect(offer.getByRole("status")).toHaveText("0.6 is not a valid bool");
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);

  await page.getByRole("button", { name: "Raw" }).click();
  await typed(cell, "0.6");
  await expect(offer.getByRole("status")).toHaveText("0.6 is not a valid bool");
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);

  await page.getByRole("button", { name: "Physical" }).click();
  await typed(cell, "1");
  await expect(offer.getByText("Sets the value of FlagA to 1")).toBeVisible();
  expect(readFileSync(join(gui.directory, SENSOR_HUB)).equals(before)).toBe(true);
});

// What the page writes of a number typed, and what Physical shows of one held.

test("a physical value typed into a float block is planned as the shortest float that reads back as it", async ({
  page,
  copiedGui,
}) => {
  // A float32 block counted in tenths, holding 3, 7, 1 and 2: the double arithmetic planned 0.7
  // as 6.999999999999999 and 0.3 as 2.9999999999999996.
  const gui = await copiedGui("demo", valueDOf("float32", { factor: 0.1 }, [3, 7, 1, 2]));
  await openValues(page, gui.address, "ValueD", "SensorHub");
  const grid = page.getByRole("grid", { name: "Values of ValueD" });
  await expectRow(grid, ["0.3", "0.7", "0.1", "0.2"]);

  // What a cell reads, typed back, is the count it holds: nothing to set.
  await typed(grid.getByRole("textbox", { name: "element 1" }), "0.3");
  await expect(page.getByRole("region", { name: "Set the cell" })).toHaveCount(0);

  await typed(grid.getByRole("textbox", { name: "element 1" }), "0.7");
  const offer = page.getByRole("region", { name: "Set the cell" });
  await expect(offer.getByText("Sets element 1 of ValueD to 0.7")).toBeVisible();
  await page.getByRole("button", { name: "Show changes" }).click();
  // The file lays the array out a number to a line: 3 goes, and 7 comes, a float's written as a
  // float - not 6.999999999999999.
  await expect(offer.locator(".removed")).toHaveText([/^-\s+3,$/]);
  await expect(offer.locator(".added")).toHaveText([/^\+\s+7\.0,$/]);
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => definitionOf(gui.directory, SENSOR_HUB, "ValueD").init)
    .toEqual([7, 7, 1, 2]);
  expect(readFileSync(join(gui.directory, SENSOR_HUB), "utf8")).toMatch(/\n\s+7\.0,\n/);
});

test("FLT_MAX typed into a float32 cell is planned as its own double, which the server takes", async ({
  page,
  copiedGui,
}) => {
  // The briefest spelling of FLT_MAX, 3.4028235e38, is a double past FLT_MAX's own: planned as
  // that, it was refused as not fitting into float32, however FLT_MAX was typed. The float32's
  // own double, 3.4028234663852886e+38, is the most the server's range for it takes.
  const gui = await copiedGui("demo", valueDOf("float32", { kind: "identity" }, [1, 2]));
  await openValues(page, gui.address, "ValueD", "SensorHub");
  const grid = page.getByRole("grid", { name: "Values of ValueD" });
  await typed(grid.getByRole("textbox", { name: "element 1" }), "3.4028235e38");
  const offer = page.getByRole("region", { name: "Set the cell" });
  await expect(offer.getByText("Sets element 1 of ValueD to 3.4028234663852886e+38")).toBeVisible();
  await expect(offer.getByRole("status")).toHaveCount(0);
  await offer.getByRole("button", { name: "Show changes" }).click();
  await expect(offer.locator(".added")).toHaveText([/^\+\s+3\.4028234663852886e\+38,$/]);
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => definitionOf(gui.directory, SENSOR_HUB, "ValueD").init)
    .toEqual([3.4028234663852886e38, 2]);
  // And the cell reads it so: what it shows, typed or pasted, is what the server takes.
  await expect(grid.getByRole("textbox", { name: "element 1" })).toHaveValue(
    "3.4028234663852886e+38",
  );
});

test("C's FLT_MAX typed into a float32 cell in raw is planned as the float32 it rounds to", async ({
  page,
  copiedGui,
}) => {
  // 3.4028235e38 lies past FLT_MAX's own double, which the server's range for a float32 refuses;
  // in raw it is sent as the float32 it rounds to, FLT_MAX's own double, as in physical.
  const gui = await copiedGui("demo", valueDOf("float32", { kind: "identity" }, [1, 2]));
  await openValues(page, gui.address, "ValueD", "SensorHub");
  await page.getByRole("button", { name: "Raw" }).click();
  const grid = page.getByRole("grid", { name: "Values of ValueD" });
  await typed(grid.getByRole("textbox", { name: "element 1" }), "3.4028235e38");
  const offer = page.getByRole("region", { name: "Set the cell" });
  await expect(offer.getByText("Sets element 1 of ValueD to 3.4028234663852886e+38")).toBeVisible();
  await expect(offer.getByRole("status")).toHaveCount(0);
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => definitionOf(gui.directory, SENSOR_HUB, "ValueD").init)
    .toEqual([3.4028234663852886e38, 2]);
});

test("a value of more than twelve significant digits reads whole in physical", async ({
  page,
  copiedGui,
}) => {
  // A float64 counted one to one: twelve digits read 1234567890123 as 1234567890120, and
  // 1.23456789012345 as 1.23456789012.
  const gui = await copiedGui(
    "demo",
    valueDOf("float64", { factor: 1 }, [1234567890123, 1.23456789012345]),
  );
  await openValues(page, gui.address, "ValueD", "SensorHub");
  const grid = page.getByRole("grid", { name: "Values of ValueD" });
  await expectRow(grid, ["1234567890123", "1.23456789012345"]);
  await page.getByRole("button", { name: "Raw" }).click();
  await expectRow(grid, ["1234567890123", "1.23456789012345"]);
});

// The page has no arithmetic for a table of points, so an object under one is in raw: nothing on the
// page shows a count as the physical value it is not.

test("an object under a table is read, typed into and pasted into in raw counts, and says why", async ({
  page,
  copiedGui,
}) => {
  const table = {
    interpolate: true,
    points: [
      [0, -40],
      [1024, 25],
      [2048, 60],
      [4095, 140],
    ],
  };
  const gui = await copiedGui("demo", valueDOf("uint16", table, [0, 1024, 4095]));
  await openValues(page, gui.address, "ValueD", "SensorHub");
  const grid = page.getByRole("grid", { name: "Values of ValueD" });
  await expectRow(grid, ["0", "1024", "4095"]);
  await expect(
    page.getByText(
      "'ValueD' is converted by a table of points, which this page does not work out: " +
        "the grid shows and takes raw counts",
      { exact: true },
    ),
  ).toBeVisible();
  await expect(page.getByRole("group", { name: "Physical or raw" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Raw" })).toHaveCount(0);
  // The line above the grid still names the conversion, and the limits the table gives.
  await expect(
    page.getByText("measurement · uint16 · no unit · table, 4 points · -40 … 140", { exact: true }),
  ).toBeVisible();

  // 60 is the physical value of 2048 counts: typed here it is 60 counts, said so and written so.
  await typed(grid.getByRole("textbox", { name: "element 2" }), "60");
  await expect(page.getByText("Sets element 2 of ValueD to 60")).toBeVisible();
  // The grid takes no paste while an Apply is under way, which the file does not say is over.
  await caughtUpAfter(page, gui, () =>
    page.getByRole("button", { name: "Apply to 1 file" }).click(),
  );
  expect(definitionOf(gui.directory, SENSOR_HUB, "ValueD").init).toEqual([0, 60, 4095]);

  await paste(page, "1\t2\t3");
  await expect(page.getByText("Replaces every value of ValueD")).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => definitionOf(gui.directory, SENSOR_HUB, "ValueD").init)
    .toEqual([1, 2, 3]);
});

// A block pasted is held as it was pasted, as a cell typed into is, and read against the file as it
// stands: what a physical value comes to in counts is the conversion's to say, and the file can
// change it under an open page.
test("a block pasted in physical is read again as its conversion changes, and refused under a table", async ({
  page,
  copiedGui,
}) => {
  const under = (conversion: Record<string, unknown>) => valueDOf("uint16", conversion, [0, 2, 4]);
  const gui = await copiedGui("demo", under({ factor: 0.5 }));
  await openValues(page, gui.address, "ValueD", "SensorHub");
  await paste(page, "60\t25\t30");
  const offer = page.getByRole("region", { name: "Replace the values" });
  const apply = offer.getByRole("button", { name: "Apply to 1 file" });
  await expect(apply).toBeVisible();

  const table = {
    interpolate: true,
    points: [
      [0, -40],
      [4095, 140],
    ],
  };
  await caughtUpAfter(page, gui, () => under(table)(gui.directory));
  await expect(offer.getByRole("status")).toHaveText(
    "'60' is a physical value, and this page works out no raw count from a table",
  );
  await expect(apply).toHaveCount(0);

  // 60 is 120 counts of a half, and 240 of a quarter.
  await caughtUpAfter(page, gui, () => under({ factor: 0.25 })(gui.directory));
  await apply.click();
  await expect
    .poll(() => definitionOf(gui.directory, SENSOR_HUB, "ValueD").init)
    .toEqual([240, 100, 120]);
});

// The grid's columns and rows are the shape's, and a cell the file does not state is drawn hollow:
// drawn from what the file states, a curve of six over an axis stating three breakpoints would draw
// three cells, and a short init would read 0 in the cells it lacks.

test("a curve's grid has its shape's columns, and a cell the file does not state is hollow", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", shortCurveA);
  await openValues(page, gui.address, "CurveA");
  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  // Six columns, the shape's; each breakpoint the axis states labels its own.
  await expect(grid.getByRole("columnheader")).toHaveText([
    "AxisA (Hz)",
    "0",
    "800",
    "1600",
    "",
    "",
    "",
  ]);
  await expect(grid.getByRole("textbox", { name: "element 1", exact: true })).toHaveValue("12");
  await expect(grid.getByRole("textbox", { name: "element 2", exact: true })).toHaveValue("9");
  for (const element of [3, 4, 5, 6]) {
    const cell = grid.getByRole("textbox", { name: `element ${element}, not stated`, exact: true });
    await expect(cell).toHaveValue("");
    await expect(cell).toHaveClass("hollow");
  }
  await expect(
    page.getByText(
      "Paste 1 row of 6 values from a spreadsheet to replace them all, or one value into a " +
        "cell to set it.",
      {
        exact: true,
      },
    ),
  ).toBeVisible();

  // Typed into, a hollow cell plans what `set_cell` writes: the whole init, the cells it lacked 0.
  await typed(grid.getByRole("textbox", { name: "element 5, not stated", exact: true }), "7.5");
  const offer = page.getByRole("region", { name: "Set the cell" });
  await expect(offer.getByText("Sets element 5 of CurveA to 7.5 ms")).toBeVisible();
  await offer.getByRole("button", { name: "Show changes" }).click();
  await expect(offer.locator(".added")).toHaveText([/"init": \[1200, 900, 0, 0, 750, 0\],$/]);
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "CurveA").init)
    .toEqual([1200, 900, 0, 0, 750, 0]);
  // Shown at once: the file states every cell now.
  await expect(grid.getByRole("textbox", { name: "element 5", exact: true })).toHaveValue("7.5");
  await expect(grid.getByRole("textbox", { name: "element 6", exact: true })).toHaveValue("0");

  // A map's rows are its shape's too: MapA's file writes two of its four, and the other two are
  // drawn, every cell of them hollow - where the grid drew the rows the file wrote.
  await openValues(page, gui.address, "MapA");
  const map = page.getByRole("grid", { name: "Values of MapA" });
  await expect(map.getByRole("rowheader")).toHaveText(["0", "30", "70", "100"]);
  await expect(map.getByRole("textbox", { name: "element 2, 6", exact: true })).toHaveValue("14");
  for (const column of [1, 6]) {
    const cell = map.getByRole("textbox", {
      name: `element 4, ${column}, not stated`,
      exact: true,
    });
    await expect(cell).toHaveValue("");
  }
});

test("a table pasted over the very values written offers nothing", async ({ page, gui }) => {
  // The server answers a plan whose edit leaves the file as it was with no change, and the page
  // draws no offer for it - where an Apply would write the file as it is and leave an undo.
  await openValues(page, gui.address, "CurveA");
  const offer = page.getByRole("region", { name: "Replace the values" });
  await paste(page, "12\t9\t8\t7.5\t7\t6.6");
  await expect(offer.getByText("Changes 1 file: controller.ddd.json")).toBeVisible();

  // CurveA's own six values: the page's own request for them is answered with nothing to change.
  const answered = page.waitForResponse(
    (response) =>
      response.url().includes("/api/values-plan?") &&
      response.url().includes(encodeURIComponent("1200,900,800,750,700,650")),
  );
  await paste(page, "12\t9\t8\t7.5\t7\t6.5");
  expect((await (await answered).json()).changes).toEqual([]);
  await expect(offer).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);
});

test("Enter settles what was typed and writes nothing", async ({ page, gui }) => {
  // Typed and settled by Enter, a cell has the grid say what it sets, then offer `Show changes` and
  // `Apply to 1 file`: no cell writes on its own. Enter does not apply, or a reader finishing a
  // number the way every other field in this interface trains them to would write the file without
  // ever pressing Apply. The preview still standing afterwards is itself the evidence: an apply
  // clears the cell being edited, and the offer with it.
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "CurveA");

  const cell = page.getByRole("textbox", { name: "element 3" });
  await typed(cell, "7.5");
  await cell.press("Enter");
  await expect(page.getByText("Sets element 3 of CurveA to 7.5 ms")).toBeVisible();
  const apply = page.getByRole("button", { name: "Apply to 1 file" });
  await expect(apply).toBeVisible();
  expect(readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);

  // And the button that does write still writes, from the very same settled cell.
  await apply.click();
  await expect
    .poll(() => readFileSync(join(gui.directory, CONTROLLER), "utf8"))
    .toContain('"init": [1200, 900, 750, 750, 700, 650]');
});

test("a cell changed is put back", async ({ page, gui }) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "CurveA");

  await typed(page.getByRole("textbox", { name: "element 3" }), "7.5");
  await caughtUpAfter(page, gui, () =>
    page.getByRole("button", { name: "Apply to 1 file" }).click(),
  );

  const undo = page.getByRole("button", { name: "Undo element 3 of CurveA" });
  await expect(undo).toBeVisible();
  await undo.click();
  const strip = page.getByRole("region", { name: "Undo" });
  await expect(strip.getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  await strip.getByRole("button", { name: "Put back 1 file" }).click();

  await expect.poll(() => readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
});

// The cells typed are held together, and one plan, one Apply and one undo cover them all: planned
// one at a time, a second cell typed would put the first back as it was, with nothing said, and
// offer the one change, and a curve retuned in three points would take an Apply for each.
test("three cells typed into a curve are held together, written by one Apply and put back by one undo", async ({
  page,
  gui,
}) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "CurveA");
  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  await typed(grid.getByRole("textbox", { name: "element 1" }), "13");
  await typed(grid.getByRole("textbox", { name: "element 2" }), "14");
  await typed(grid.getByRole("textbox", { name: "element 3" }), "15");
  await expectRow(grid, ["13", "14", "15", "7.5", "7", "6.5"]);
  const offer = page.getByRole("region", { name: "Set the cells" });
  await expect(
    offer.getByText(
      "Sets 3 elements of CurveA: element 1 to 13 ms; element 2 to 14 ms; element 3 to 15 ms. " +
        "Changes 1 file: controller.ddd.json",
      { exact: true },
    ),
  ).toBeVisible();
  await offer.getByRole("button", { name: "Show changes" }).click();
  await expect(offer.getByText('"init": [1300, 1400, 1500, 750, 700, 650],')).toBeVisible();
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(1);

  await caughtUpAfter(page, gui, () =>
    offer.getByRole("button", { name: "Apply to 1 file" }).click(),
  );
  // 13, 14 and 15 ms, in the file's counts of 0.01 ms.
  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "CurveA").init)
    .toEqual([1300, 1400, 1500, 750, 700, 650]);
  await expectRow(grid, ["13", "14", "15", "7.5", "7", "6.5"]);
  await expect(page.getByRole("region", { name: "Set the cells" })).toHaveCount(0);

  await page.getByRole("button", { name: "Undo 3 elements of CurveA" }).click();
  const strip = page.getByRole("region", { name: "Undo" });
  await expect(strip.getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  await strip.getByRole("button", { name: "Put back 1 file" }).click();
  await expect.poll(() => readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
  await expectRow(grid, ["12", "9", "8", "7.5", "7", "6.5"]);
});

// A refused cell holds Apply back for every cell typed, since one Apply writes them all, and says
// which it is; a cell typed back to its file's value sets nothing. A cell keeps the reading it was
// typed in: turned to raw, the grid shows the count it sets.
test("a refused cell among those typed holds Apply back and is named, and one typed back sets nothing", async ({
  page,
  gui,
}) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "CurveA");
  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  const offer = page.getByRole("region", { name: "Set the cells" });
  const apply = page.getByRole("button", { name: /^Apply to/ });
  await typed(grid.getByRole("textbox", { name: "element 1" }), "13");
  await typed(grid.getByRole("textbox", { name: "element 2" }), "1;5");
  await expect(offer.getByRole("status")).toHaveText(
    "element 2 of 'CurveA' is refused: '1;5' is not a number",
  );
  await expect(apply).toHaveCount(0);

  // Element 2's own 9 ms: it sets nothing, and element 1 is planned alone.
  await typed(grid.getByRole("textbox", { name: "element 2" }), "9");
  await expect(offer.getByText("Sets element 1 of CurveA to 13 ms")).toBeVisible();
  await expect(offer.getByRole("status")).toHaveCount(0);

  // In raw, element 1 shows the 1300 counts its 13 ms sets, and 70000 typed into element 3 is
  // refused by the server, which names it among the cells it is sent.
  await page.getByRole("button", { name: "Raw" }).click();
  await expectRow(grid, ["1300", "900", "800", "750", "700", "650"]);
  await typed(grid.getByRole("textbox", { name: "element 3" }), "70000");
  await expect(offer.getByRole("status")).toHaveText(
    "element 3 of 'CurveA' is refused: 70000 does not fit into uint16 (0 .. 65535)",
  );
  await expect(apply).toHaveCount(0);
  expect(readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
});

// A pasted table replaces every value, and takes the place of the cells typed before it; a cell
// typed after it takes the table's place in turn.
test("a table pasted over typed cells takes their place, and a cell typed after it takes the table's", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "CurveA");
  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  await typed(grid.getByRole("textbox", { name: "element 1" }), "13");
  await typed(grid.getByRole("textbox", { name: "element 2" }), "14");
  await expect(
    page.getByText("Sets 2 elements of CurveA: element 1 to 13 ms; element 2 to 14 ms"),
  ).toBeVisible();

  await paste(page, "12.5\t9.5\t8.5\t8\t7.5\t7");
  await expect(
    page
      .getByRole("region", { name: "Replace the values" })
      .getByText("Replaces every value of CurveA"),
  ).toBeVisible();
  await expect(page.getByRole("region", { name: "Set the cells" })).toHaveCount(0);
  await expectRow(grid, ["12", "9", "8", "7.5", "7", "6.5"]);

  await typed(grid.getByRole("textbox", { name: "element 3" }), "15");
  await expect(
    page
      .getByRole("region", { name: "Set the cell" })
      .getByText("Sets element 3 of CurveA to 15 ms"),
  ).toBeVisible();
  await expect(page.getByRole("region", { name: "Replace the values" })).toHaveCount(0);
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "CurveA").init)
    .toEqual([1200, 900, 1500, 750, 700, 650]);
});

// Several cells were planned as the whole table the page held, the numbers nobody typed sent back
// as the page reads them: written again, a 3.0 came out 3, and a value the datatype cannot hold,
// left in a cell nobody touched, refused the cells typed. Each cell typed is set where it stands.
test("the cells typed are written where they stand, the numbers nobody typed as the file spells them", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", spelledValueD);
  await openValues(page, gui.address, "ValueD", "SensorHub");
  const grid = page.getByRole("grid", { name: "Values of ValueD" });
  await typed(grid.getByRole("textbox", { name: "element 1" }), "9");
  await typed(grid.getByRole("textbox", { name: "element 2" }), "8");
  await expect(
    page.getByText("Sets 2 elements of ValueD: element 1 to 9; element 2 to 8"),
  ).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  // The two typed are a float's, written as floats; 3.0 is as the file spells it.
  await expect
    .poll(() => readFileSync(join(gui.directory, SENSOR_HUB), "utf8"))
    .toContain('"init": [9.0, 8.0, 3.0]');
});

test("a value nobody typed that its datatype cannot hold does not hold up the cells typed", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", (directory) =>
    writeBlockAInit(directory, [0, 12, 28, 52, 84, 124, 180, 9999]),
  );
  await openValues(page, gui.address, "BlockA", "UserInterface");
  const grid = page.getByRole("grid", { name: "Values of BlockA" });
  await typed(grid.getByRole("textbox", { name: "element 1" }), "1");
  await typed(grid.getByRole("textbox", { name: "element 2" }), "2");
  await expect(
    page.getByText("Sets 2 elements of BlockA: element 1 to 1; element 2 to 2"),
  ).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => definitionOf(gui.directory, USER_INTERFACE, "BlockA").init)
    .toEqual([1, 2, 28, 52, 84, 124, 180, 9999]);
});

test("a value applied from a file that changed on disk is refused, and applied once the page has caught up", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "CurveA");
  await typed(page.getByRole("textbox", { name: "element 3" }), "7.5");
  const apply = page.getByRole("button", { name: "Apply to 1 file" });
  await expect(apply).toBeEnabled();

  // CurveA's last value changes under the plan the grid holds, one digit for another, written
  // where the session's own watcher does not see it (`writeUnseen`): only the Apply's own
  // fingerprint check sees it.
  const path = join(gui.directory, CONTROLLER);
  const before = readFileSync(path, "utf8");
  const changed = before.replace(
    '"init": [1200, 900, 800, 750, 700, 650]',
    '"init": [1200, 900, 800, 750, 700, 640]',
  );
  expect(changed).not.toBe(before);
  writeUnseen(gui.directory, CONTROLLER, changed);
  await caughtUpAfter(page, gui, () => apply.click());
  const refused = page.getByRole("region", { name: "Set the cell" }).getByRole("status");
  const stale =
    "A file changed on disk, so nothing was written. The page now shows the files as they are.";
  await expect(refused).toHaveText(stale);
  expect(readFileSync(path, "utf8")).toBe(changed);

  // The watcher never notices the change, and nothing needs it to: refusing the Apply as stale,
  // the server asks for the analysis itself (`Session._refused`), which reads the file as it is.
  // The grid shows that analysis landed - CurveA's last value as the outside change left it - and
  // the sentence is still there: it is held until the reader's next choice, not until a revision.
  await expect(page.getByRole("textbox", { name: "element 6" })).toHaveValue("6.4");
  await expect(refused).toHaveText(stale);

  // Apply, offered under the sentence for the file as it now is, pressed again is that choice:
  // the sentence goes, and the cell is written beside the outside change.
  await apply.click();
  await expect
    .poll(() => readFileSync(path, "utf8"))
    .toContain('"init": [1200, 900, 750, 750, 700, 640]');
  await expect(refused).toHaveCount(0);
});

// The paste's own five: a table pasted from a spreadsheet replaces every value of an object in one
// edit, the way `paste` (demo.ts) delivers one - a `DataTransfer` dispatched as a real `paste`
// event, since Playwright cannot put a table on the system clipboard.

/** The five-row block a reader would copy from MapA's own Raw grid: AxisA's breakpoints across
 * the top, AxisB's down the side, and 1..24 filled in underneath in row-major order - so the
 * file's first row and its last come to exactly `[1, 2, 3, 4, 5, 6]` and
 * `[19, 20, 21, 22, 23, 24]`. `pasted()` only counts the header's shape and drops its text
 * (`objectValues.ts`'s own `header ? cells.slice(1).map((row) => row.slice(1))`), so what the
 * corner and the breakpoints actually read makes no difference to the parse - they are spelled
 * out here only so the block reads like one a spreadsheet would hand back. */
const MAP_A_PASTE = [
  "AxisB\t0\t3200\t6400\t12800\t19200\t32000",
  "0\t1\t2\t3\t4\t5\t6",
  "60\t7\t8\t9\t10\t11\t12",
  "140\t13\t14\t15\t16\t17\t18",
  "200\t19\t20\t21\t22\t23\t24",
].join("\n");

/** MapA's own shape (4 rows of 6), three cells of the first row three ways over what sint8
 * holds - columns 1, 3 and 6 - and every other cell in range, so the server's refusal names
 * exactly those three and nothing else drags a fourth offender into the sentence. */
const MAP_A_OVER_RANGE = [
  "200\t1\t300\t1\t1\t400",
  "1\t1\t1\t1\t1\t1",
  "1\t1\t1\t1\t1\t1",
  "1\t1\t1\t1\t1\t1",
].join("\n");

// A journey of a failure outliving a paste - a cell's apply failed for a reason other than
// staleness, then a table pasted over it, asserting no trace of the old failure remains - is not
// folded into this one. The out-of-range cell above ("a value the datatype cannot hold is refused,
// and nothing is written") cannot reach one: `_value_plan` (`api.py`) runs `set_cell`'s own range
// check before ever answering a plan, so a value out of range never renders an `Apply to` button at
// all - that test's own `toHaveCount(0)` is exactly this - and `apply.mutate()`, whose refusal is
// the only one `ValuesPage.tsx` sets its `failed` to, is never reached. Nothing reachable through a
// cell's own Apply button fails non-stale without the file also changing underneath it, which is
// staleness itself, unless the server is made to fail on the Apply's own request: the mechanism of
// "a cell's apply the server fails on says so in its words, keeps its Apply, and is sent once",
// further down this file. It stops at that refusal: no journey pastes a table over it.
test("a pasted curve replaces every value in one edit", async ({ page, gui }) => {
  await openValues(page, gui.address, "CurveA");

  await paste(page, "12.004\t9.5\t8.5\t8\t7.5\t7");
  // The object's own shape: the sentence takes nothing for a header.
  await expect(
    page.getByText("Replaces every value of CurveA. Changes 1 file: controller.ddd.json", {
      exact: true,
    }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => readFileSync(join(gui.directory, CONTROLLER), "utf8"))
    .toContain('"init": [1200, 950, 850, 800, 750, 700]');
  // 12.004 has no raw count of its own - stored as the nearest one, 1200, then shown as what was
  // stored. The single-cell journey "a physical value no raw count represents shows what was
  // stored" already makes this claim for a typed cell; this journey re-reads the grid after a paste
  // to make it true of one.
  await expect(page.getByRole("textbox", { name: "element 1" })).toHaveValue("12");
  await expect(page.getByRole("button", { name: "Undo the values of CurveA" })).toBeVisible();
});

test("a pasted map takes its header row and column", async ({ page, gui }) => {
  await openValues(page, gui.address, "MapA");
  await page.getByRole("button", { name: "Raw" }).click();

  await paste(page, MAP_A_PASTE);
  await expect(
    page
      .getByRole("region", { name: "Replace the values" })
      .getByText(
        "Replaces every value of MapA; the first row and column pasted are taken for a header " +
          "and not written. Changes 1 file: controller.ddd.json",
        { exact: true },
      ),
  ).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();

  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "MapA").init[0])
    .toEqual([1, 2, 3, 4, 5, 6]);
  expect(definitionOf(gui.directory, CONTROLLER, "MapA").init[3]).toEqual([19, 20, 21, 22, 23, 24]);
});

// A table with a row and a column more than the object's own shape is taken to have a header,
// whatever it holds, and its first row and column are left out - and the sentence over the preview
// says so, for a reader who meant something else to learn it before opening Show changes.
test("two rows of four pasted into a curve of three say that their first row and column are not written", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", curveOfThree);
  await openValues(page, gui.address, "CurveA");
  await page.getByRole("button", { name: "Raw" }).click();
  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  await expectRow(grid, ["1200", "900", "800"]);

  await paste(page, "10\t20\t30\t40\n50\t60\t70\t80");
  const offer = page.getByRole("region", { name: "Replace the values" });
  await expect(
    offer.getByText(
      "Replaces every value of CurveA; the first row and column pasted are taken for a header " +
        "and not written. Changes 1 file: controller.ddd.json",
      { exact: true },
    ),
  ).toBeVisible();
  await expect(offer.getByRole("button", { name: "Show changes" })).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "CurveA").init)
    .toEqual([60, 70, 80]);
});

// One value pasted where a cell has the focus - with the line break a spreadsheet puts after a
// single cell copied - sets that cell as though typed there, and joins the cells typed before it in
// one plan. Read as a table, it would be refused as one of the wrong shape, and the cells typed
// would go with it. The cell has the focus by a click, then by an arrow.
test("one value pasted into a cell sets that cell, held with the cells typed before it", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "CurveA");
  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  const cell = (element: number) => grid.getByRole("textbox", { name: `element ${element}` });
  await typed(cell(1), "13");
  await cell(2).click();
  await expect(cell(2)).toBeFocused();
  // Taken by the page, which puts the value in the field itself: the browser drops nothing in.
  expect(await pasteWhereFocused(page, "14\n")).toBe(true);
  await expect(cell(2)).toHaveValue("14");
  await expect(cell(1)).toHaveValue("13");

  await cell(2).press("ArrowRight");
  await expect(cell(3)).toBeFocused();
  expect(await pasteWhereFocused(page, "15\r\n")).toBe(true);
  await expectRow(grid, ["13", "14", "15", "7.5", "7", "6.5"]);
  await expect(
    page
      .getByRole("region", { name: "Set the cells" })
      .getByText(
        "Sets 3 elements of CurveA: element 1 to 13 ms; element 2 to 14 ms; element 3 to 15 ms",
      ),
  ).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "CurveA").init)
    .toEqual([1300, 1400, 1500, 750, 700, 650]);
});

// A paste of no text - an empty one, or an image alone, whose text is empty - leaves the cell it is
// pasted into as it was, as a text field keeps its own: the page takes nothing of it, and the grid
// reads no table of it, which would empty the cell's field.
test("a paste with no text leaves the cell pasted into as it was, and the cells typed beside it", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "CurveA");
  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  const cell = (element: number) => grid.getByRole("textbox", { name: `element ${element}` });
  await typed(cell(1), "13");
  await typed(cell(2), "14");
  const sentence = page
    .getByRole("region", { name: "Set the cells" })
    .getByText("Sets 2 elements of CurveA: element 1 to 13 ms; element 2 to 14 ms");
  await expect(sentence).toBeVisible();
  await expect(cell(2)).toBeFocused();
  expect(await pasteWhereFocused(page, "")).toBe(false);
  await expect(cell(2)).toHaveValue("14");
  await expect(cell(1)).toHaveValue("13");
  await expect(sentence).toBeVisible();
  await expect(page.getByText(/^expected 1 row of 6/)).toHaveCount(0);
});

// One value is a cell's only where a cell has the focus: anything more pasted into a cell, and
// one value pasted with the focus on no cell, is a table, which replaces every value in place of
// the cells typed before it.
test("a table pasted into a cell replaces every value, and one value pasted beside the cells is a table", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "CurveA");
  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  await typed(grid.getByRole("textbox", { name: "element 1" }), "13");
  await grid.getByRole("textbox", { name: "element 3" }).click();
  expect(await pasteWhereFocused(page, "12.5\t9.5\t8.5\t8\t7.5\t7\n")).toBe(true);
  await expect(
    page
      .getByRole("region", { name: "Replace the values" })
      .getByText("Replaces every value of CurveA. Changes 1 file: controller.ddd.json", {
        exact: true,
      }),
  ).toBeVisible();
  await expectRow(grid, ["12", "9", "8", "7.5", "7", "6.5"]);

  await page.getByRole("button", { name: "Raw" }).focus();
  expect(await pasteWhereFocused(page, "1400")).toBe(true);
  await expect(
    page.getByText("expected 1 row of 6, or 2 rows of 7 with a header; got 1 row of 1"),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);
});

test("a block of the wrong shape is refused and nothing is written", async ({ page, gui }) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "CurveA");

  await paste(page, ["1\t2\t3\t4\t5\t6", "7\t8\t9\t10\t11\t12"].join("\n"));
  await expect(
    page.getByText("expected 1 row of 6, or 2 rows of 7 with a header; got 2 rows of 6"),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);

  expect(readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
});

test("a value the datatype cannot hold names every offender", async ({ page, gui }) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "MapA");
  await page.getByRole("button", { name: "Raw" }).click();

  await paste(page, MAP_A_OVER_RANGE);
  await expect(
    page.getByText(
      "3 elements of 'MapA' are refused: " +
        "element 1, 1 because 200 does not fit into sint8 (-128 .. 127); " +
        "element 1, 3 because 300 does not fit into sint8 (-128 .. 127); " +
        "element 1, 6 because 400 does not fit into sint8 (-128 .. 127)",
    ),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);

  expect(readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
});

test("a pasted table is put back", async ({ page, gui }) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "CurveA");

  await paste(page, "13\t9.5\t8.5\t8\t7.5\t7");
  await caughtUpAfter(page, gui, () =>
    page.getByRole("button", { name: "Apply to 1 file" }).click(),
  );

  const undo = page.getByRole("button", { name: "Undo the values of CurveA" });
  await expect(undo).toBeVisible();
  await undo.click();
  const strip = page.getByRole("region", { name: "Undo" });
  await expect(strip.getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  await caughtUpAfter(page, gui, () =>
    strip.getByRole("button", { name: "Put back 1 file" }).click(),
  );

  await expect.poll(() => readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
  // The Apply let the table go: it is not offered again over the values put back.
  await expect(page.getByRole("region", { name: "Replace the values" })).toHaveCount(0);
});

// The demo carries no finding on its own, so this journey's is built from outside - BlockA's own
// init pushed past what a uint8 holds, saved from outside the page as every fixture above is. This
// is the one route a screenshot cannot draw and no Vitest may touch: `ComponentPage.tsx`'s own
// findings list must send a same-file `values`-kind finding to the grid rather than let its
// in-place shortcut open the variable's panel instead.
test("a finding on an object's init leads to its grid, not its panel", async ({ page, gui }) => {
  writeBlockAInit(gui.directory, [0, 12, 28, 52, 84, 124, 180, 9999]);
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Table" }).click();
  await page.getByRole("button", { name: "UserInterface", exact: true }).click();

  const finding = page.getByRole("link", {
    name: "init value 9999 does not fit into uint8 (0 .. 255)",
  });
  await expect(finding).toBeVisible({ timeout: CHANGE_ANALYSIS_WAIT_MS });
  await finding.click();

  await expect(page).toHaveURL(/\/component\?file=[^&]+&variable=BlockA&view=values$/);
  await expect(page.getByRole("heading", { name: "BlockA", level: 1 })).toBeVisible();
  await expect(page.getByRole("button", { name: "Back to UserInterface" })).toBeVisible();
  const grid = page.getByRole("grid", { name: "Values of BlockA" });
  await expectRow(grid, ["0", "12", "28", "52", "84", "124", "180", "9999"]);
  // The finding the reader followed is drawn on the grid too, which is what carrying it
  // through `ValuesReply.findings` is for - and what this journey rendered without asserting.
  await expect(page.getByText("init value 9999 does not fit into uint8 (0 .. 255)")).toBeVisible();
});

// A shape no grid draws, reached the only two ways there are to reach it - the address, and a
// finding on its own init - since the Shape column offers no button for one. Both the refusal
// and the way out of it are the subject: a refusal that left the reader on an empty page with
// a sentence would be its own dead end.
test("a shape deeper than a grid is shown, not offered, and says so with a way back", async ({
  page,
  gui,
}) => {
  widenBlockA(gui.directory);
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Table" }).click();
  await page.getByRole("button", { name: "UserInterface", exact: true }).click();

  // Plain text in the Shape column, not a button onto a grid that refuses the moment it opens.
  await expect(page.getByRole("button", { name: "Show the values of BlockA" })).toHaveCount(0, {
    timeout: CHANGE_ANALYSIS_WAIT_MS,
  });
  await expect(page.getByRole("gridcell", { name: "2 × 2 × 2" })).toBeVisible();

  await page
    .getByRole("link", { name: "init value 9999 does not fit into uint8 (0 .. 255)" })
    .click();
  await expect(page.getByRole("heading", { name: "BlockA", level: 1 })).toBeVisible();
  await expect(
    page.getByText("'BlockA' has 3 dimensions, and a grid draws at most two"),
  ).toBeVisible();
  await page.getByRole("button", { name: "Back to UserInterface" }).click();
  await expect(page.getByRole("grid", { name: "Declarations of UserInterface" })).toBeVisible();
});

// The other side of that rule, and the one nothing in examples/ has: a curve naming a type
// rather than stating its own storage. It is still a numeric table - its shape follows from its
// axis and the type it names is a scalar one - so it is still offered, and the grid it opens
// draws exactly the readings it drew before the type was named.
test("a curve naming a scalar type keeps its button, and its grid", async ({ page, gui }) => {
  typeCurveA(gui.directory);
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();

  // CurveA is the thirteenth of Controller's fourteen declarations: its own row is inside the box's
  // own visible rect at this viewport (measured, its own top 3px above the box's own bottom), but
  // the Shape button inside it is not - clipped by the box's own overflow a few pixels further down
  // the row than its own top is. Scrolled to before either cell of its row is asked for, not after.
  const button = page.getByRole("button", { name: "Show the values of CurveA" });
  await scrolledIntoView(page, "Declarations of Controller", button);
  // The Type cell reads the type, since there is no datatype of its own to read.
  await expect(page.getByRole("gridcell", { name: "Millis_t" })).toBeVisible();
  await button.click();

  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  await expect(grid.getByRole("rowheader")).toHaveText(["CurveA (ms)"]);
  await expectRow(grid, ["12", "9", "8", "7.5", "7", "6.5"]);
});

// `scroll-padding-top` pinned a second way: the stylesheet test beside `.findings-window`'s own
// (findingsWindow.test.ts) checks the rule is written; this walks it with the keyboard. At this
// viewport the box is 432px tall, and Controller's header and fourteen rows 495px, so Control+End
// leaves the box scrolled to its end, 63px: the second row, ValueB, whose top is at 66px, is then
// drawn 3px below the box's own top - inside the scrolled view, under the 33px sticky header.
// Twelve ArrowUps walk the focus from the fourteenth row (MapA) to it. Every row on the way is
// clear of the header, so React Aria's scroll to the focused row moves the box for ValueB alone,
// and only with the rule: `scroll-padding-top` moves the top of the box's scroll port down below
// the header, so ValueB counts as out of view and is scrolled to just below the header (to 33px);
// without it, ValueB counts as in view and stays under the header. Not Control+Home: that scrolls
// the box to 0, where the first row sits below the header, rule or no rule.
test("a row walked back up near the top stops below the sticky header, not under it", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  const grid = page.getByRole("grid", { name: "Declarations of Controller" });
  const header = grid.getByRole("columnheader").first();
  const lastRow = grid.getByRole("row").last();
  const walkedRow = page.getByRole("row", { name: /ValueB/ });
  // Focused, not clicked: a click would also select the row, opening its own panel, which
  // narrows the table and races the walk below over the same frame.
  await lastRow.evaluate((node) => (node as HTMLElement).focus());
  await page.keyboard.press("Control+End");
  // Control+End moves the box by Chrome's own smooth scroll, about 150ms long: React Aria leaves
  // End's default alone in a table that selects by toggling, and a key held with Control never
  // sets its keyboard modality, so it scrolls nothing itself. MapA is drawn - the Virtualizer's
  // overscan - before that scroll even starts, so the walk waits instead for MapA to sit whole
  // inside the box, which it does only once the box stands at its end. Started sooner, the
  // ArrowUps race the smooth scroll, which can carry ValueB under the header after the walk has
  // reached it.
  await expect.poll(() => withinBox(page, "Declarations of Controller", lastRow)).toBe(true);
  for (let step = 0; step < 12; step += 1) await page.keyboard.press("ArrowUp");
  // Polled, not read once: React Aria scrolls a newly focused row into view in an animation frame
  // after the key that focused it, not while it handles the key.
  await expect
    .poll(async () => {
      const headerBottom = await header.evaluate((node) => node.getBoundingClientRect().bottom);
      const rowTop = await walkedRow.evaluate((node) => node.getBoundingClientRect().top);
      return rowTop - headerBottom;
    })
    .toBeGreaterThanOrEqual(-1);
});

test("the values grid says it is reading the values until they are read", async ({ page, gui }) => {
  // Only the values page asks for an object's grid (`getValues`): `/api/value-plan` and
  // `/api/values-plan` are other pathnames. Held from before the page opens, it is the read this
  // journey is about.
  const release = await held(page, "/api/values");
  const reading = page.getByText("Reading the values…", { exact: true });
  try {
    await openValues(page, gui.address, "CurveA");
    // The line stands alone: no heading and no way back until the grid is read.
    await expect(reading).toBeVisible();
    await expect(page.getByRole("heading", { name: "CurveA" })).toHaveCount(0);
  } finally {
    release();
  }
  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  await expect(grid.getByRole("rowheader")).toHaveText(["CurveA (ms)"]);
  await expect(reading).toHaveCount(0);
});

test("the values failing to load leave the server's own error, under the heading and beside the way back", async ({
  page,
  gui,
}) => {
  const failed = await failing(page, "/api/values", "http");
  await openValues(page, gui.address, "CurveA");

  // A first read that fails shows the error alone, but for what every refusal of this page keeps:
  // the heading the reader opened and the way back.
  await expect(page.getByRole("heading", { name: "CurveA", level: 1, exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Back to Controller", exact: true })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveText(SERVER_FAILED);
  await expect(page.getByRole("grid", { name: "Values of CurveA" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Physical", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Raw", exact: true })).toHaveCount(0);
  expect(failed()).toBeGreaterThanOrEqual(1);
});

// An object renamed from outside while its grid is open: the grid's next read, keyed by the new
// revision, asks the server for a name the project no longer has. The page keeps what the reader
// opened - its heading - and says why there is nothing under it, with the way back that the
// heading row always carries: every refusal keeps the heading and the way back.
test("an object renamed under its open grid is said to be declared no longer, with the way back to its component", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "CurveA");
  const grid = page.getByRole("grid", { name: "Values of CurveA" });
  await expect(grid.getByRole("rowheader")).toHaveText(["CurveA (ms)"]);

  // Written plainly, so that the watcher sees it, under a name of another length: the size moves
  // as well as the stamp (`stamped`, session.py). Nothing else in examples/demo names CurveA, so
  // the project still loads clean and the rename is the only change the next revision brings.
  const path = join(gui.directory, CONTROLLER);
  const text = readFileSync(path, "utf8");
  const renamed = text.replace('"name": "CurveA"', '"name": "CurveGone"');
  if (renamed === text) throw new Error(`${CONTROLLER} names no CurveA`);
  writeFileSync(path, renamed, "utf8");

  // The server's own refusal, in its words (`grid_of`, object_values.py, answered 404 by
  // `Api._values`): the one alert on the page, under the heading the reader opened, with the grid
  // gone - a refusal is never kept (`refusedRead`), so the grid of the revision before does not
  // stay beside it: it would offer cells of an object the project no longer has.
  await expect(page.getByRole("alert")).toHaveText("the project declares no 'CurveA'", {
    timeout: CHANGE_ANALYSIS_WAIT_MS,
  });
  await expect(page.getByRole("heading", { name: "CurveA", level: 1, exact: true })).toBeVisible();
  await expect(grid).toHaveCount(0);

  // The way back names the component the grid was opened from - read from the state's own list of
  // files, not from the object, which is gone - and leads to it, where the renamed declaration is.
  const back = page.getByRole("button", { name: "Back to Controller", exact: true });
  await expect(back).toBeVisible();
  await back.click();
  await expect(page).toHaveURL(/\/component\?file=[^&]+$/);
  await expect(
    page.getByRole("heading", { name: "Controller", level: 1, exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("grid", { name: "Declarations of Controller" })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

/** Controller's ValueH, a scalar, made to state a list for its `init` - an object of no shape
 * holding a list, which `ddd check` reports as `init-invalid` and the grid has no value in. */
function listedForAScalar(directory: string): void {
  const path = join(directory, CONTROLLER);
  const data = JSON.parse(readFileSync(path, "utf8"));
  const declaration = data.component.interface.find(
    (entry: { definition: { name: string } }) => entry.definition.name === "ValueH",
  );
  declaration.definition.init = [1, 2];
  writeFileSync(path, `${JSON.stringify(data, null, 2)}\n`, "utf8");
}

test("a scalar holding a list opened by its values address says it has no cell, with the way back", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", listedForAScalar);
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await expect(page).toHaveURL(/\/component\?file=[^&]+$/);
  // The component's address as the page spells it, the file in it as it spells every file, so that
  // the way back finds the component by it.
  const component = page.url();

  // The address a values route is written as (`hrefOf`, lib/route.ts), for a declaration with no
  // value to show: ValueH is a scalar, which holds a list here. This tab's token is in local
  // storage, so the page is signed in.
  await page.goto(`${component}&variable=ValueH&view=values`);
  await expect(page.getByRole("heading", { name: "ValueH", level: 1, exact: true })).toBeVisible();
  await expect(
    page.getByText("'ValueH' has no cell for a value to sit in", { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("grid")).toHaveCount(0);

  const back = page.getByRole("button", { name: "Back to Controller", exact: true });
  await expect(back).toBeVisible();
  await back.click();
  await expect(
    page.getByRole("heading", { name: "Controller", level: 1, exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("grid", { name: "Declarations of Controller" })).toBeVisible();
});

// The commonest value of a project, a calibration parameter's, has a control of its own: its row's
// Shape column reads `scalar` and opens its page as a grid of one cell - 3200 raw, 800 Hz - with
// the toggle every grid has, no table to paste into and no picture of one point.
test("a scalar's value is one cell, read physical and raw", async ({ page, gui }) => {
  await openValues(page, gui.address, "ParameterA");

  const grid = page.getByRole("grid", { name: "Values of ParameterA" });
  await expect(grid.getByRole("columnheader")).toHaveText(["", "Value"]);
  await expect(grid.getByRole("rowheader")).toHaveText(["ParameterA (Hz)"]);
  const cell = grid.getByRole("textbox", { name: "the value" });
  await expect(cell).toHaveValue("800");

  await page.getByRole("button", { name: "Raw" }).click();
  await expect(grid.getByRole("rowheader")).toHaveText(["ParameterA"]);
  await expect(cell).toHaveValue("3200");

  // Nothing of a table or a picture: one value is typed, and one point plots nothing.
  await expect(page.getByText(/values from a spreadsheet/)).toHaveCount(0);
  await expect(page.getByRole("img", { name: /plotted against/ })).toHaveCount(0);
  await expect(page.getByText("Stated once, for every cell.")).toHaveCount(0);
  // A table pasted into the one cell is taken for nothing: no plan is asked, and no refusal drawn.
  await paste(page, "5");
  await expect(page.getByRole("region", { name: "Replace the values" })).toHaveCount(0);
  await expect(page.getByText(/has no cell for a value to sit in/)).toHaveCount(0);
});

test("a scalar's value is typed key by key, written at its own init, and put back", async ({
  page,
  gui,
}) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "ParameterA");

  const cell = page.getByRole("textbox", { name: "the value" });
  await typed(cell, "1000");
  await expect(cell).toHaveValue("1000");
  await expect(page.getByText("Sets the value of ParameterA to 1000 Hz")).toBeVisible();
  await expect(page.getByText("Changes 1 file: controller.ddd.json")).toBeVisible();
  await page.getByRole("button", { name: "Show changes" }).click();
  await expect(page.getByText('"init": 4000,')).toBeVisible();

  await caughtUpAfter(page, gui, () =>
    page.getByRole("button", { name: "Apply to 1 file" }).click(),
  );
  await expect.poll(() => definitionOf(gui.directory, CONTROLLER, "ParameterA").init).toBe(4000);
  // Only the one line: the rest of the declaration is as the file states it.
  expect(definitionOf(gui.directory, CONTROLLER, "ParameterA").description).toBe(
    "Single calibratable constant",
  );
  await expect(cell).toHaveValue("1000");

  await page.getByRole("button", { name: "Undo the value of ParameterA" }).click();
  const strip = page.getByRole("region", { name: "Undo" });
  await strip.getByRole("button", { name: "Put back 1 file" }).click();
  await expect.poll(() => readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
});

// A grid of one cell: the value pasted into it is the cell's text, as typed, not dropped in by the
// browser beside the text the field held.
test("one value pasted into a scalar's cell sets it", async ({ page, gui }) => {
  await openValues(page, gui.address, "ParameterA");
  const cell = page.getByRole("textbox", { name: "the value" });
  await cell.click();
  expect(await pasteWhereFocused(page, "1000\r\n")).toBe(true);
  await expect(cell).toHaveValue("1000");
  await expect(page.getByText("Sets the value of ParameterA to 1000 Hz")).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect.poll(() => definitionOf(gui.directory, CONTROLLER, "ParameterA").init).toBe(4000);
});

test("a scalar stating no init gains one, which the preview shows", async ({ page, gui }) => {
  expect(definitionOf(gui.directory, SENSOR_HUB, "ValueC")).not.toHaveProperty("init");
  await openValues(page, gui.address, "ValueC", "SensorHub");

  // The one cell states no value, and is hollow.
  const cell = page.getByRole("textbox", { name: "the value, not stated", exact: true });
  await expect(cell).toHaveValue("");
  await expect(page.getByText("Nothing is stated.")).toBeVisible();
  await typed(cell, "21.5");
  await expect(page.getByText("Sets the value of ValueC to 21.5 degC")).toBeVisible();
  await page.getByRole("button", { name: "Show changes" }).click();
  await expect(page.getByText('"init": 21.5')).toBeVisible();

  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect.poll(() => definitionOf(gui.directory, SENSOR_HUB, "ValueC").init).toBe(21.5);
});

test("an object initialised with text says so on its values page, which only a reader offers", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  // Controller produces StateName and states its text itself (`"init": "OFF"`), so its own row
  // offers no grid: the Shape cell reads 16 as plain text.
  await expect(page.getByRole("rowheader", { name: "StateName", exact: true })).toBeVisible();
  await expect(
    page.getByRole("row", { name: "StateName", exact: true }).getByRole("gridcell", {
      name: "16",
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Show the values of StateName" })).toHaveCount(0);

  // UserInterface reads it and states no init, and its row offers no grid either: the producer's
  // text is what the server sees, so the Shape cell reads 16 as plain text. The page that says
  // what the producer wrote is still reached by its address.
  await page.goto(gui.address);
  await page.getByRole("button", { name: "UserInterface", exact: true }).click();
  await expect(page.getByRole("rowheader", { name: "StateName", exact: true })).toBeVisible();
  await expect(
    page.getByRole("row", { name: "StateName", exact: true }).getByRole("gridcell", {
      name: "16",
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Show the values of StateName" })).toHaveCount(0);
  const address = new URL(page.url());
  address.searchParams.set("variable", "StateName");
  address.searchParams.set("view", "values");
  await page.goto(address.toString());
  await expect(
    page.getByRole("heading", { name: "StateName", level: 1, exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("'StateName' is initialised with text, not with a grid", { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("grid", { name: "Values of StateName" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Physical", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Raw", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Back to UserInterface" })).toBeVisible();
});

test("a grid that states nothing is drawn hollow with no picture, says so, and takes its first values", async ({
  page,
  copiedGui,
}) => {
  // ValueB's init taken out of SensorHub, its one producer, before the server starts: the grid is
  // of a shaped object that states nothing, which the startup code zeroes (`_filled`). No cell is
  // one the file states, so each is hollow, not a greyed 0.
  const gui = await copiedGui("demo", stateNothingOfValueB);
  await openValues(page, gui.address, "ValueB");
  const grid = page.getByRole("grid", { name: "Values of ValueB" });
  for (const element of [1, 2, 3, 4]) {
    const cell = grid.getByRole("textbox", { name: `element ${element}, not stated`, exact: true });
    await expect(cell).toHaveValue("");
    await expect(cell).toHaveClass("hollow");
  }
  const nothing = page.getByText("Nothing is stated.", { exact: true });
  await expect(nothing).toBeVisible();
  // The picture follows the cells: the file states no point, so none is drawn, nor a line of the
  // startup code's zeros under the hollow cells. Drawn with the grid, it would be here by now; it
  // is drawn once the file states values (below).
  const picture = page.getByRole("img", { name: /plotted against/ });
  await expect(picture).toHaveCount(0);
  // One producer, so the grid is writable and a paste is offered.
  await expect(
    page.getByText(
      "Paste 1 row of 4 values from a spreadsheet to replace them all, or one value into a " +
        "cell to set it.",
      {
        exact: true,
      },
    ),
  ).toBeVisible();

  await typed(grid.getByRole("textbox", { name: "element 2, not stated", exact: true }), "1");
  await expect(page.getByText("Sets element 2 of ValueB to 1 V")).toBeVisible();
  await expect(page.getByText("Changes 1 file: sensor_hub.ddd.json")).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  // `set_cell` writes the whole `init` where none was written: the other cells keep their zeros.
  await expect
    .poll(() => definitionOf(gui.directory, SENSOR_HUB, "ValueB").init)
    .toEqual([0, 1000, 0, 0]);
  await expect(nothing).toHaveCount(0);
  // The file states four values now, and the picture draws them.
  await expect(picture).toBeVisible();
});

test("a grid stated once for every cell says so, and one cell set writes every value", async ({
  page,
  gui,
}) => {
  // UserInterface's CurveB states `"init": 200`, one number for its six cells.
  await openValues(page, gui.address, "CurveB", "UserInterface");
  const grid = page.getByRole("grid", { name: "Values of CurveB" });
  await expect(grid.getByRole("rowheader")).toHaveText(["CurveB (%)"]);
  // 200 raw counts, times the conversion's 0.5.
  await expectRow(grid, ["100", "100", "100", "100", "100", "100"]);
  const once = page.getByText("Stated once, for every cell.", { exact: true });
  await expect(once).toBeVisible();

  await typed(grid.getByRole("textbox", { name: "element 3" }), "50");
  await expect(page.getByText("Sets element 3 of CurveB to 50 %")).toBeVisible();
  await expect(page.getByText("Changes 1 file: user_interface.ddd.json")).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  // `set_cell` writes the one number out as the list it stands for, with the cell set in it.
  await expect
    .poll(() => definitionOf(gui.directory, USER_INTERFACE, "CurveB").init)
    .toEqual([200, 200, 100, 200, 200, 200]);
  await expect(once).toHaveCount(0);
});

test("a grid nothing produces is read only, and says why", async ({ page, copiedGui }) => {
  // SensorHub's declaration of ValueB taken out before the server starts: Controller and
  // UserInterface still read it, and it resolves, with no owner and no file to set it in.
  const gui = await copiedGui("demo", producedByNobody);
  await openValues(page, gui.address, "ValueB");
  const grid = page.getByRole("grid", { name: "Values of ValueB" });
  await expect(grid.getByRole("textbox", { name: "element 1" })).toBeDisabled();
  await expect(
    page.getByText("nothing produces 'ValueB', so it has no values to set", { exact: true }),
  ).toBeVisible();
  // A grid with nothing to write into has nothing to paste into either: nor does it take a block of
  // the shape it would hold, which a grid it took would plan.
  await expect(page.getByText(/^Paste /)).toHaveCount(0);
  await paste(page, "1\t2\t3\t4");
  await twoFrames(page);
  await expect(page.getByRole("region", { name: "Replace the values" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);
});

test("a grid more than one place produces is read only, and says why", async ({
  page,
  copiedGui,
}) => {
  // UserInterface's reading of ValueB made a producing declaration of it, beside SensorHub's: the
  // analysis reads one of them (an owner is named), the index holds both, so no one file is the
  // grid's.
  const gui = await copiedGui("demo", producedTwice);
  await openValues(page, gui.address, "ValueB");
  const grid = page.getByRole("grid", { name: "Values of ValueB" });
  await expect(grid.getByRole("textbox", { name: "element 1" })).toBeDisabled();
  await expect(
    page.getByText(
      "'ValueB' is produced in more than one place, so there is no one file to set it in",
      { exact: true },
    ),
  ).toBeVisible();
  await expect(page.getByText(/^Paste /)).toHaveCount(0);
  await paste(page, "1\t2\t3\t4");
  await twoFrames(page);
  await expect(page.getByRole("region", { name: "Replace the values" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);
});

test("a cell's apply the server fails on says so in its words, keeps its Apply, and is sent once", async ({
  page,
  gui,
}) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "CurveA");
  const cell = page.getByRole("textbox", { name: "element 3" });
  await typed(cell, "7.5");
  await expect(page.getByText("Sets element 3 of CurveA to 7.5 ms")).toBeVisible();
  await expect(page.getByText("Changes 1 file: controller.ddd.json")).toBeVisible();
  const apply = page.getByRole("button", { name: "Apply to 1 file" });
  await expect(apply).toBeEnabled();
  // Registered once the plan is drawn: `/api/value-plan`, which draws it, goes through either way.
  const failed = await failing(page, "/api/edit", "http");
  await apply.click();

  // `refusalOf`, through the grid's `onError`. The plan's own checks (the range, the shape) refuse
  // before an Apply is offered, so what reaches this one is the server failing on its request.
  await expect(page.getByRole("region", { name: "Set the cell" }).getByRole("status")).toHaveText(
    `The change was refused: ${SERVER_FAILED}`,
  );
  // The grid keeps its Apply and what was typed (the panels that write withdraw theirs).
  await expect(apply).toBeEnabled();
  await expect(cell).toHaveValue("7.5");
  // A guard against a write by another path: the POST is answered by `failing`, not the server.
  expect(readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
  // A POST is never sent again.
  expect(failed()).toBe(1);
});

test("a block of values pasted that the server fails on says so in its words, keeps its Apply, and is sent once", async ({
  page,
  gui,
}) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await openValues(page, gui.address, "CurveA");
  await paste(page, "12.004\t9.5\t8.5\t8\t7.5\t7");
  const replacing = page.getByRole("region", { name: "Replace the values" });
  await expect(
    replacing.getByText("Replaces every value of CurveA. Changes 1 file: controller.ddd.json", {
      exact: true,
    }),
  ).toBeVisible();
  const apply = replacing.getByRole("button", { name: "Apply to 1 file" });
  await expect(apply).toBeEnabled();
  // Registered once the plan is drawn: `GET /api/values-plan`, which draws it, goes through either way.
  const failed = await failing(page, "/api/edit", "http");
  await apply.click();

  // The pasted block's offer says the failure where it offers, as a typed cell's does.
  await expect(replacing.getByRole("status")).toHaveText(
    `The change was refused: ${SERVER_FAILED}`,
  );
  await expect(apply).toBeEnabled();
  // The POST is answered by `failing`, not the server: the file is as it was.
  expect(readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
  // A POST is never sent again.
  expect(failed()).toBe(1);
});

test("a values address naming a file the project does not include still draws the grid, and goes back to the component", async ({
  page,
  gui,
}) => {
  // A component dropped from the project, its file still on disk: beside the project's own, where
  // the include `components/*.ddd.json` does not reach it.
  writeFileSync(
    join(gui.directory, "retired.ddd.json"),
    readFileSync(join(gui.directory, CONTROLLER)),
  );
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await expect(page).toHaveURL(/\/component\?file=[^&]+$/);

  // Controller's address as the page spells it, with the file changed to the retired one - spelled
  // as the page spells every file, absolute and posix-separated, whatever the system - the
  // variable and the view a values route is written with.
  const retired = `${gui.directory.replaceAll("\\", "/")}/retired.ddd.json`;
  const address = new URL(page.url());
  address.searchParams.set("file", retired);
  address.searchParams.set("variable", "CurveA");
  address.searchParams.set("view", "values");
  await page.goto(address.toString());

  // A grid is found by the object's name, whichever file the route names; only the way back,
  // which names the component by that file, finds none of the project's.
  await expect(page.getByRole("grid", { name: "Values of CurveA" })).toBeVisible();
  const back = page.getByRole("button", { name: "Back to component", exact: true });
  await expect(back).toBeVisible();
  await back.click();
  await expect(page.getByRole("alert")).toHaveText(
    `${retired} is not a description file of the open project`,
  );
});

/** The Undo control joins a values grid's heading after the way back to the component, just before
 * the row's status, as the project's own heading has it: drawn before it, it would move "Back to
 * Controller" by its width as the Apply's edit reaches the state, and a press made on Back would
 * then open the strip. */
test("the way back keeps its place in a values grid's heading as the Undo control joins it", async ({
  page,
  gui,
}) => {
  await openValues(page, gui.address, "CurveA");
  const back = page.getByRole("button", { name: "Back to Controller", exact: true });
  const cell = page.getByRole("textbox", { name: "element 3" });
  await expect(cell).toHaveValue("8");
  await expect(back).toBeVisible();
  const before = await placed(back);
  await typed(cell, "7.5");
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect(page.getByRole("button", { name: "Undo element 3 of CurveA" })).toBeVisible();
  expect(await placed(back)).toEqual(before);
});

test("a scalar naming a scalar type reads scalar, and its value is typed, written and read back", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", namingAScalarType);
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  // A value block naming it keeps its dimensions and is a button too; a declaration naming a
  // struct, as SensorHub's does, is neither.
  await expect(page.getByRole("button", { name: "Show the values of GainRow" })).toBeVisible();
  const open = page.getByRole("button", { name: "Show the values of GainA" });
  await scrolledIntoView(page, "Declarations of Controller", open);
  await expect(open).toHaveText("scalar");
  await open.click();

  const cell = page.getByRole("textbox", { name: "the value" });
  await expect(cell).toHaveValue("2.5");
  await typed(cell, "5");
  await expect(page.getByText("Sets the value of GainA to 5 Hz")).toBeVisible();
  await page.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect.poll(() => definitionOf(gui.directory, CONTROLLER, "GainA").init).toBe(20);
  expect(definitionOf(gui.directory, CONTROLLER, "GainA").typename).toBe("Gain_t");

  // The value block naming the same type opens a row of three, read through the type's conversion.
  await page.getByRole("button", { name: "Back to Controller" }).click();
  const row = page.getByRole("button", { name: "Show the values of GainRow" });
  await scrolledIntoView(page, "Declarations of Controller", row);
  await row.click();
  const grid = page.getByRole("grid", { name: "Values of GainRow" });
  await expect(grid.getByRole("rowheader")).toHaveText(["GainRow (Hz)"]);
  await expectRow(grid, ["0.25", "0.5", "0.75"]);
});

// A variable's description is the declaration's own, written from the panel of the component's
// page - one `set` at its `description` in that file, undone as any edit is - and the panel says
// what is edited elsewhere.
test("a declaration's description is read in its panel, written, put back, and taken away by the empty text", async ({
  page,
  gui,
}) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("row", { name: /ParameterA/ }).click();
  const panel = page.getByRole("complementary", { name: "ParameterA" });
  const field = panel.getByRole("textbox", { name: "Description in Controller" });
  await expect(field).toHaveValue("Single calibratable constant");
  // What the panel does not do, and where it is done.
  await expect(
    panel.getByText(
      "Renaming the variable and changing its scope are done in its file, in the editor.",
      { exact: true },
    ),
  ).toBeVisible();

  await field.fill("Engine speed gain");
  const describing = panel.getByRole("region", { name: "Describe the declaration" });
  await expect(
    describing.getByText(
      "Sets the description of ParameterA in Controller. Changes 1 file: controller.ddd.json",
    ),
  ).toBeVisible();
  await describing.getByRole("button", { name: "Show changes" }).click();
  await expect(describing.getByText('"description": "Engine speed gain",')).toBeVisible();
  await caughtUpAfter(page, gui, () =>
    describing.getByRole("button", { name: "Apply to 1 file" }).click(),
  );
  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "ParameterA").description)
    .toBe("Engine speed gain");
  await expect(field).toHaveValue("Engine speed gain");
  await expect(describing.getByRole("button", { name: "Apply to 1 file" })).toHaveCount(0);
  await expect(describing.getByText(/Sets the description/)).toHaveCount(0);

  // Emptied, the key goes: the model's default is the empty text.
  await field.fill("");
  await expect(
    describing.getByText(
      "Takes the description of ParameterA out of Controller. Changes 1 file: controller.ddd.json",
    ),
  ).toBeVisible();
  await caughtUpAfter(page, gui, () =>
    describing.getByRole("button", { name: "Apply to 1 file" }).click(),
  );
  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "ParameterA"))
    .not.toHaveProperty("description");

  // Both edits put back, one at a time: the second undo restores the file as it was.
  const strip = page.getByRole("region", { name: "Undo" });
  for (let step = 0; step < 2; step += 1) {
    await page.getByRole("button", { name: "Undo the description of ParameterA" }).click();
    await caughtUpAfter(page, gui, () =>
      strip.getByRole("button", { name: "Put back 1 file" }).click(),
    );
    if (step === 0) {
      // The first undo puts the emptied field back to the text it had after the first edit.
      await expect(field).toHaveValue("Engine speed gain");
    }
  }
  await expect.poll(() => readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
  // The earlier description is shown, and no offer is drawn for what the undo restored.
  await expect(field).toHaveValue("Single calibratable constant");
  await expect(describing.getByRole("button", { name: "Apply to 1 file" })).toHaveCount(0);
  await expect(describing.getByText(/Sets the description|Takes the description/)).toHaveCount(0);
});

// What an edit wrote shows at once. The file is read again after the write; the field holds what
// was applied meanwhile, and a read held back by the journey is the interim state that an
// auto-retrying assertion cannot otherwise see.
/** A description's plan on its way: the panel says so where its consequence will stand,
 * and says the consequence once the plan has come, held until then. */
test("a description the server fails on says so in its words over the plan asked again, which a press sends again", async ({
  page,
  gui,
}) => {
  const before = readFileSync(join(gui.directory, CONTROLLER));
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("row", { name: /ParameterA/ }).click();
  const panel = page.getByRole("complementary", { name: "ParameterA" });
  const field = panel.getByRole("textbox", { name: "Description in Controller" });
  await field.fill("Engine speed gain");
  const describing = panel.getByRole("region", { name: "Describe the declaration" });
  const apply = describing.getByRole("button", { name: "Apply to 1 file" });
  await expect(apply).toBeEnabled();

  // The page's only request to `/api/edit` is an Apply's POST, failed from here on.
  const failed = await failing(page, "/api/edit", "http");
  await apply.click();
  const refused = describing.getByRole("status");
  await expect(refused).toHaveText(`The change was refused: ${SERVER_FAILED}`);
  // Under the sentence, held until the reader's next choice, the plan asked again once the Apply
  // was answered, and its Apply (`offerShown`), as every panel offers it; what was typed stays.
  await expect(
    describing.getByText(
      "Sets the description of ParameterA in Controller. Changes 1 file: controller.ddd.json",
    ),
  ).toBeVisible();
  await expect(apply).toBeEnabled();
  await expect(refused).toHaveText(`The change was refused: ${SERVER_FAILED}`);
  await expect(field).toHaveValue("Engine speed gain");
  expect(readFileSync(join(gui.directory, CONTROLLER)).equals(before)).toBe(true);
  expect(failed()).toBe(1);
  // Pressed, it is sent again, and refused again.
  await apply.click();
  await expect.poll(failed).toBe(2);
  await expect(refused).toHaveText(`The change was refused: ${SERVER_FAILED}`);
});

test("a description whose plan the server fails on when asked again offers nothing to press beside the refusal", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("row", { name: /ParameterA/ }).click();
  const panel = page.getByRole("complementary", { name: "ParameterA" });
  const field = panel.getByRole("textbox", { name: "Description in Controller" });
  await field.fill("Engine speed gain");
  const describing = panel.getByRole("region", { name: "Describe the declaration" });
  const plan = describing.getByText(
    "Sets the description of ParameterA in Controller. Changes 1 file: controller.ddd.json",
  );
  await expect(plan).toBeVisible();

  // From here on the server fails the Apply, and the plan the panel asks again once the Apply is
  // answered: the query keeps the plan it had, whose fingerprints the server would refuse.
  const edits = await failing(page, "/api/edit", "http");
  const plans = await failing(page, "/api/description-plan", "http");
  await describing.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect(describing.getByRole("status")).toHaveText(
    `The change was refused: ${SERVER_FAILED}`,
  );
  await expect.poll(plans).toBeGreaterThanOrEqual(1);
  // Beside its plan's own refusal, a write offers nothing to apply (`offerShown`), the refusal of
  // the Apply said over it - once every query the Apply asked again has answered too.
  await expect(describing.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);
  await expect(plan).toHaveCount(0);
  await expect(field).toBeEnabled();
  await expect(describing.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);
  expect(edits()).toBe(1);
});

test("a description typed says it is planning while its plan is on its way", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("row", { name: /ParameterA/ }).click();
  const panel = page.getByRole("complementary", { name: "ParameterA" });
  const describing = panel.getByRole("region", { name: "Describe the declaration" });

  const release = await held(page, "/api/description-plan");
  try {
    await panel
      .getByRole("textbox", { name: "Description in Controller" })
      .fill("Engine speed gain");
    await expect(describing.getByText("Planning…", { exact: true })).toBeVisible();
  } finally {
    release();
  }
  await expect(
    describing.getByText(
      "Sets the description of ParameterA in Controller. Changes 1 file: controller.ddd.json",
    ),
  ).toBeVisible();
  await expect(describing.getByText("Planning…")).toHaveCount(0);
});

test("the description field shows what an Apply wrote while the file is still being read again", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("row", { name: /ParameterA/ }).click();
  const panel = page.getByRole("complementary", { name: "ParameterA" });
  const field = panel.getByRole("textbox", { name: "Description in Controller" });
  await field.fill("Engine speed gain");
  const describing = panel.getByRole("region", { name: "Describe the declaration" });
  const apply = describing.getByRole("button", { name: "Apply to 1 file" });
  await expect(apply).toBeVisible();

  const release = await held(page, "/api/component", { every: true });
  try {
    await apply.click();
    await expect
      .poll(() => definitionOf(gui.directory, CONTROLLER, "ParameterA").description)
      .toBe("Engine speed gain");
    // The write is done and the file not read again: never the description from before it.
    await expect(field).toHaveValue("Engine speed gain", { timeout: 2000 });
  } finally {
    release();
  }
  await expect(field).toHaveValue("Engine speed gain");
  await expect(apply).toHaveCount(0);
});

// A description typed before a key is settled is planned afresh once the settle has written, and
// is not refused as stale when applied (the settle's write moved the file's fingerprint).
test("a description typed before a key is settled is applied after it", async ({ page, gui }) => {
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("row", { name: /ParameterA/ }).click();
  const panel = page.getByRole("complementary", { name: "ParameterA" });
  const field = panel.getByRole("textbox", { name: "Description in Controller" });
  const describing = panel.getByRole("region", { name: "Describe the declaration" });
  await field.fill("Engine speed gain");
  await expect(describing.getByRole("button", { name: "Apply to 1 file" })).toBeVisible();

  await panel.getByRole("row", { name: /limits/ }).click();
  await panel.getByLabel("Min").fill("400");
  const settling = panel.getByRole("region", { name: "Settle the key" });
  await caughtUpAfter(page, gui, () =>
    settling.getByRole("button", { name: "Apply to 1 file" }).click(),
  );
  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "ParameterA").limits.min)
    .toBe(400);

  await describing.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "ParameterA").description)
    .toBe("Engine speed gain");
  await expect(describing.getByText(/changed on disk/)).toHaveCount(0);
  expect(definitionOf(gui.directory, CONTROLLER, "ParameterA").limits.min).toBe(400);
});

test("a description is one declaration's own: another component's stays as it was", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("row", { name: /ValueA/ }).click();
  const panel = page.getByRole("complementary", { name: "ValueA" });
  const field = panel.getByRole("textbox", { name: "Description in Controller" });
  await field.fill("As the controller reads it");
  await panel
    .getByRole("region", { name: "Describe the declaration" })
    .getByRole("button", { name: "Apply to 1 file" })
    .click();
  await expect
    .poll(() => definitionOf(gui.directory, CONTROLLER, "ValueA").description)
    .toBe("As the controller reads it");
  expect(definitionOf(gui.directory, SENSOR_HUB, "ValueA").description).toBe(
    "Scalar measurement with a linear conversion",
  );
});

test("the project screen's own panel offers no description, and still says what is edited elsewhere", async ({
  page,
  gui,
}) => {
  // Signed in, and drawn, before the address is left: the page keeps its token for the next
  // address this tab opens only once the sign-in has been answered.
  await page.goto(gui.address);
  await expect(page.getByRole("button", { name: "Controller", exact: true })).toBeVisible();
  await page.goto(`${new URL(page.url()).origin}/project?variable=ParameterA`);
  const panel = page.getByRole("complementary", { name: "ParameterA" });
  await expect(panel).toBeVisible();
  await expect(
    panel.getByText(
      "Renaming the variable and changing its scope are done in its file, in the editor.",
    ),
  ).toBeVisible();
  await expect(panel.getByRole("textbox")).toHaveCount(0);
  await expect(panel.getByRole("region", { name: "Describe the declaration" })).toHaveCount(0);
});

test("the Graph and the values grid take the window, and the other pages keep the 1,100 px measure", async ({
  page,
  gui,
}) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  const app = page.locator(".app");
  const widthOf = async () => (await app.boundingBox())?.width ?? 0;
  // The window less any scrollbar of the page's own.
  const window = () => page.evaluate(() => document.documentElement.clientWidth);

  await page.goto(gui.address);
  await expect(page.getByRole("region", { name: "Modules" })).toBeVisible();
  expect(await widthOf()).toBe(await window());
  // The canvas fills what the page gives it, less the page's own padding on each side.
  const canvas = await page.getByRole("region", { name: "Modules" }).boundingBox();
  expect(canvas?.width).toBeGreaterThan(1700);

  await page.getByRole("link", { name: "Table" }).click();
  await expect(page.getByRole("grid", { name: "Components" })).toBeVisible();
  expect(await widthOf()).toBe(1100);

  await openValues(page, gui.address, "CurveA");
  await expect(page.getByRole("grid", { name: "Values of CurveA" })).toBeVisible();
  expect(await widthOf()).toBe(await window());

  // The component's own page, one step back, is a table's page again.
  await page
    .getByRole("button", { name: /^Back to/ })
    .first()
    .click();
  await expect(page.getByRole("heading", { name: "Controller", level: 1 })).toBeVisible();
  expect(await widthOf()).toBe(1100);
});

test("a plot's readings keep every digit of the longest value a cell holds, inside the box", async ({
  page,
  copiedGui,
}) => {
  // CurveA as a uint32 whose cells hold 4294967295 counts: ten digits raw, eleven characters in ms.
  const gui = await copiedGui("demo", (directory) => {
    const path = join(directory, CONTROLLER);
    const data = JSON.parse(readFileSync(path, "utf8"));
    const entry = data.component.interface.find(
      (declaration: { definition: { name: string } }) => declaration.definition.name === "CurveA",
    );
    entry.definition.datatype = "uint32";
    entry.definition.init = [4294967295, 900, 800, 750, 700, 650];
    writeFileSync(path, `${JSON.stringify(data, null, 2)}\n`);
  });
  await openValues(page, gui.address, "CurveA");
  const plot = page.getByRole("img", { name: "plotted against AxisA" });
  const sides = plot.locator(".values-plot-side");
  await expect(sides).toHaveText(["42949672.95", "6.5"]);
  for (const reading of ["physical", "raw"]) {
    if (reading === "raw") await page.getByRole("button", { name: "Raw" }).click();
    const frame = await plot.boundingBox();
    const marker = await plot.locator("circle").first().boundingBox();
    for (const box of await sides.evaluateAll((nodes) =>
      nodes.map((node) => {
        const { left, right } = node.getBoundingClientRect();
        return { left, right };
      }),
    )) {
      expect(box.left).toBeGreaterThanOrEqual(frame?.x ?? 0);
      expect(box.right).toBeLessThan(marker?.x ?? 0);
    }
  }
});
