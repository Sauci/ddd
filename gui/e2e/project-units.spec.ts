import { existsSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import {
  CONTROLLER,
  driftIn,
  failing,
  held,
  PUMP,
  replaced,
  restamp,
  SERVER_FAILED,
  typedIntoChooser,
  UNITS,
  writeUnseen,
} from "./demo";
import {
  CHANGE_ANALYSIS_WAIT_MS,
  caughtUpAfter,
  changedAndAnalysed,
  expect,
  test,
} from "./fixtures";

/** The entries of a units file as it stands on disk: objects, in both examples' units files. */
function entriesOf(file: string): { unit: string; description: string }[] {
  return (
    JSON.parse(readFileSync(file, "utf8")) as { units: { unit: string; description: string }[] }
  ).units;
}

/** The demo's units in use, as adoption lists them: sorted, code unit by code unit. */
const DEMO_UNITS = ["%", "Hz", "V", "degC", "ms"];

test("adopting writes the units in use into a units file the project includes, and reports nothing more", async ({
  page,
  gui,
}) => {
  const adopted = join(gui.directory, UNITS);
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Table" }).click();
  const summary = page.locator(".summary");
  await expect(summary).toBeVisible();
  const reported = await summary.innerText();

  await page.getByRole("link", { name: "Units" }).click();
  await expect(page).toHaveURL(/\?view=units$/);
  await expect(page.getByText("5 units · no units file")).toBeVisible();
  // Without a units file, a unit's panel says where it is stated, and nothing of a vocabulary.
  await page.getByRole("row", { name: "ms", exact: true }).click();
  const ms = page.getByRole("complementary", { name: "ms" });
  await expect(ms.getByText("stated in 1 place, 1 file", { exact: true })).toBeVisible();
  const banner = page.getByRole("status").filter({ hasText: "This project has no units file" });
  await expect(banner).toContainText("with the 5 units in use");
  await banner.getByRole("button", { name: "Show changes" }).click();
  const preview = page.getByRole("complementary", { name: "Adopt a vocabulary" });
  await expect(preview.getByText("Changes 2 files: demo.ddd.json, units.ddd.json")).toBeVisible();
  await expect(preview.getByText("units.ddd.json, new")).toBeVisible();
  await preview.getByRole("button", { name: "Adopt 5 units" }).click();

  // The file created, listing every unit in use, and included in the project.
  await expect.poll(() => existsSync(adopted)).toBe(true);
  expect(entriesOf(adopted)).toEqual(DEMO_UNITS.map((unit) => ({ unit, description: "" })));
  const project = JSON.parse(readFileSync(join(gui.directory, "demo.ddd.json"), "utf8"));
  expect(project.project.includes).toContain(UNITS);
  await expect(page.getByText("5 units · all in the vocabulary")).toBeVisible({
    timeout: CHANGE_ANALYSIS_WAIT_MS,
  });
  await expect(banner).toHaveCount(0);
  await expect(preview).toHaveCount(0);

  // Every unit is in the vocabulary now, with a description to write.
  for (const unit of DEMO_UNITS) {
    await page.getByRole("row", { name: unit, exact: true }).click();
    const panel = page.getByRole("complementary", { name: unit });
    await expect(panel.getByText("in the vocabulary, units.ddd.json")).toBeVisible();
    await expect(panel.getByRole("textbox", { name: "Description" })).toHaveValue("");
  }

  // And nothing is reported that was not reported before.
  await page.getByRole("link", { name: "Table" }).click();
  await expect(summary).toHaveText(reported);
});

test("a unit renamed from its panel is renamed everywhere, merging into the vocabulary's spelling", async ({
  page,
  vocabularyGui,
}) => {
  const pump = join(vocabularyGui.directory, PUMP);
  const units = join(vocabularyGui.directory, UNITS);
  // PumpSpeed's unit drifted to a spelling the vocabulary does not list, saved from outside.
  const before = await changedAndAnalysed(vocabularyGui, () =>
    driftIn(vocabularyGui.directory, PUMP, "PumpSpeed", "RPM"),
  );
  const vocabulary = readFileSync(units);
  await page.goto(vocabularyGui.address);
  await page.getByRole("link", { name: "Units" }).click();
  await expect(page.getByText("5 units · 1 not in the vocabulary")).toBeVisible();
  // Its finding puts it first.
  await expect(page.getByRole("rowheader").first()).toHaveText("RPM");
  await page.getByRole("row", { name: "RPM", exact: true }).click();

  const panel = page.getByRole("complementary", { name: "RPM" });
  await expect(panel.getByText("not in the vocabulary · stated in 1 place, 1 file")).toBeVisible();
  await expect(panel.getByText("unknown-unit", { exact: true })).toBeVisible();
  const renaming = panel.getByRole("region", { name: "Rename" });
  const picker = renaming.getByRole("combobox", { name: "Rename RPM to" });

  // Taken from the list: another unit of the vocabulary, which RPM would merge into.
  await renaming.getByRole("button", { name: "Show the choices for Rename RPM to" }).click();
  await page.getByRole("option", { name: "kPa", exact: true }).click();
  await expect(picker).toHaveValue("kPa");
  await expect(
    renaming.getByText(
      "Changes 1 file: pump.ddd.json. kPa is in the vocabulary already, so RPM merges into it.",
    ),
  ).toBeVisible();

  // Typed and confirmed with Enter: the spelling the finding suggests.
  await typedIntoChooser(picker, "rpm");
  await picker.press("Enter");
  await expect(picker).toHaveValue("rpm");
  await expect(
    renaming.getByText(
      "Changes 1 file: pump.ddd.json. rpm is in the vocabulary already, so RPM merges into it.",
    ),
  ).toBeVisible();
  await renaming.getByRole("button", { name: "Show changes" }).click();
  await expect(renaming.locator(".hunk .removed")).toHaveText(['- "unit": "RPM",']);
  await expect(renaming.locator(".hunk .added")).toHaveText(['+ "unit": "rpm",']);
  await renaming.getByRole("button", { name: "Apply to 1 file" }).click();

  // The file is as it was before the drift, and the vocabulary untouched: rpm was listed.
  await expect.poll(() => readFileSync(pump).equals(before)).toBe(true);
  expect(readFileSync(units).equals(vocabulary)).toBe(true);
  // The panel follows the unit to its one spelling; the other is gone from the tab, unannounced.
  const merged = page.getByRole("complementary", { name: "rpm" });
  await expect(
    merged.getByText("in the vocabulary, units.ddd.json · stated in 1 place, 1 file"),
  ).toBeVisible({ timeout: CHANGE_ANALYSIS_WAIT_MS });
  await expect(page).toHaveURL(/\?view=units&unit=rpm$/);
  await expect(page.getByRole("row", { name: "RPM", exact: true })).toHaveCount(0);
  await expect(page.getByText("4 units · all in the vocabulary")).toBeVisible();
  await expect(page.getByText("no longer stated or listed")).toHaveCount(0);
});

test("a rename's text typed past the spelling chosen offers no Apply for the earlier one", async ({
  page,
  vocabularyGui,
}) => {
  const pump = join(vocabularyGui.directory, PUMP);
  await changedAndAnalysed(vocabularyGui, () =>
    driftIn(vocabularyGui.directory, PUMP, "PumpSpeed", "RPM"),
  );
  const drifted = readFileSync(pump);
  await page.goto(vocabularyGui.address);
  await page.getByRole("link", { name: "Units" }).click();
  await page.getByRole("row", { name: "RPM", exact: true }).click();
  const renaming = page
    .getByRole("complementary", { name: "RPM" })
    .getByRole("region", { name: "Rename" });
  const picker = renaming.getByRole("combobox", { name: "Rename RPM to" });
  await renaming.getByRole("button", { name: "Show the choices for Rename RPM to" }).click();
  await page.getByRole("option", { name: "kPa", exact: true }).click();
  await expect(renaming.getByRole("button", { name: "Apply to 1 file" })).toBeEnabled();
  // Another spelling typed, and left in the field: kPa is no longer what would be written.
  await picker.clear();
  await picker.pressSequentially("Kilopascal");
  await expect(picker).toHaveValue("Kilopascal");
  await expect(
    renaming.getByRole("button", { name: /^Apply to/, disabled: false, includeHidden: true }),
  ).toHaveCount(0);
  await expect(renaming.getByText(/kPa is in the vocabulary already/)).toHaveCount(0);
  await expect(
    renaming.getByText("Press Enter to take what you typed, or pick it from the list."),
  ).toBeVisible();
  expect(readFileSync(pump).equals(drifted)).toBe(true);
  // Taken with Enter, it is the spelling, and Apply is for it.
  await picker.press("Enter");
  await expect(renaming.getByText("Not one of this project's units")).toBeVisible();
  await renaming.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect.poll(() => readFileSync(pump, "utf8")).toContain('"unit": "Kilopascal"');
});

test("the vocabulary is described, added to and pruned from the units' panels", async ({
  page,
  vocabularyGui,
}) => {
  const units = join(vocabularyGui.directory, UNITS);
  // ManifoldPressure's unit drifted to a spelling the vocabulary does not list; PressureTrend
  // still states kPa.
  await changedAndAnalysed(vocabularyGui, () =>
    driftIn(vocabularyGui.directory, PUMP, "ManifoldPressure", "mbar"),
  );
  await page.goto(vocabularyGui.address);
  await page.getByRole("link", { name: "Units" }).click();
  await expect(page.getByText("5 units · 1 not in the vocabulary")).toBeVisible();

  // Described: its entry's description, written on Save.
  await page.getByRole("row", { name: "rpm", exact: true }).click();
  const rpm = page.getByRole("complementary", { name: "rpm" });
  const describing = rpm.getByRole("region", { name: "Description" });
  const description = describing.getByRole("textbox", { name: "Description" });
  await expect(description).toHaveValue("rotational speed, revolutions per minute");
  await description.fill("revolutions per minute");
  await expect(describing.getByText("Changes 1 file: units.ddd.json")).toBeVisible();
  await caughtUpAfter(page, vocabularyGui, () =>
    describing.getByRole("button", { name: "Save" }).click(),
  );
  await expect
    .poll(() => entriesOf(units)[0])
    .toEqual({ unit: "rpm", description: "revolutions per minute" });
  await expect(describing.getByText("Changes 1 file")).toHaveCount(0);
  await expect(description).toHaveValue("revolutions per minute");

  // Added: the unit outside the vocabulary, in the form the file's entries take.
  await page.getByRole("row", { name: "mbar", exact: true }).click();
  const mbar = page.getByRole("complementary", { name: "mbar" });
  await expect(mbar.getByText("not in the vocabulary · stated in 1 place, 1 file")).toBeVisible();
  const adding = mbar.getByRole("region", { name: "Add to the vocabulary" });
  await expect(adding.getByText("Changes 1 file: units.ddd.json")).toBeVisible();
  await adding.getByRole("button", { name: "Show changes" }).click();
  await expect(adding.locator(".hunk .added").last()).toContainText('"mbar"');
  await caughtUpAfter(page, vocabularyGui, () =>
    adding.getByRole("button", { name: "Add to the vocabulary" }).click(),
  );
  await expect.poll(() => entriesOf(units)).toContainEqual({ unit: "mbar", description: "" });
  await expect(
    mbar.getByText("in the vocabulary, units.ddd.json · stated in 1 place, 1 file"),
  ).toBeVisible();
  await expect(mbar.getByRole("textbox", { name: "Description" })).toHaveValue("");

  // Removed: a unit nothing states, and its panel with it, without a word of its going.
  await page.getByRole("row", { name: "degC", exact: true }).click();
  const degC = page.getByRole("complementary", { name: "degC" });
  await expect(degC.getByText("in the vocabulary, units.ddd.json · stated nowhere")).toBeVisible();
  const removing = degC.getByRole("region", { name: "Remove from the vocabulary" });
  await removing.getByRole("button", { name: "Remove from the vocabulary" }).click();
  await expect
    .poll(() => entriesOf(units).map((entry) => entry.unit))
    .toEqual(["rpm", "Nm", "kPa", "mbar"]);
  await expect(degC).toHaveCount(0);
  await expect(page.getByRole("row", { name: "degC", exact: true })).toHaveCount(0, {
    timeout: CHANGE_ANALYSIS_WAIT_MS,
  });
  await expect(page).toHaveURL(/\?view=units$/);
  await expect(page.getByText("no longer stated or listed")).toHaveCount(0);
});

test("an apply made from a panel that is out of date is refused, and the panel shows the files as they are", async ({
  page,
  vocabularyGui,
}) => {
  const units = join(vocabularyGui.directory, UNITS);
  await page.goto(vocabularyGui.address);
  await page.getByRole("link", { name: "Units" }).click();
  await page.getByRole("row", { name: "degC", exact: true }).click();
  const panel = page.getByRole("complementary", { name: "degC" });
  const removing = panel.getByRole("region", { name: "Remove from the vocabulary" });
  await expect(removing.getByText("Changes 1 file: units.ddd.json")).toBeVisible();

  // Described otherwise from outside between the preview and Apply, and kPa's entry made mbar's:
  // in as many bytes, written where the session's own watcher does not see them (`writeUnseen`),
  // so that the server reads them for the refusal alone.
  const described = replaced(units, readFileSync(units, "utf8"), '"temperature"', '"degrees (C)"');
  const kPa = '"kPa", "description": "pressure" }';
  const changed = replaced(units, described, kPa, '"mbar", "description": "pressure"}');
  writeUnseen(vocabularyGui.directory, UNITS, changed);
  await caughtUpAfter(page, vocabularyGui, () =>
    removing.getByRole("button", { name: "Remove from the vocabulary" }).click(),
  );
  const refused = removing.getByRole("status").filter({ hasText: "changed on disk" });
  await expect(refused).toBeVisible();
  expect(entriesOf(units).map((entry) => entry.unit)).toContain("degC");

  // Refusing the Apply as stale, the server asks for the analysis that reads the file as it now
  // is (`Session._refused`). The panel and the tab read the vocabulary's words from the file as it
  // stands, even of the revision refused, so neither says anything of that analysis; the tab's
  // rows are the index's, so mbar has a row only once that analysis has landed. The sentence is
  // still there then: it is held until the reader's next choice, not until a revision.
  await expect(page.getByRole("row", { name: "mbar", exact: true })).toBeVisible();
  await expect(refused).toBeVisible();
  await expect(panel.getByRole("textbox", { name: "Description" })).toHaveValue("degrees (C)");

  // Remove pressed again is that choice. Offered once the panel reads that revision, its plan is
  // that revision's own, asked for again at every one, and carries the file's new fingerprint:
  // the sentence goes, and the unit with it.
  await removing.getByRole("button", { name: "Remove from the vocabulary" }).click();
  await expect
    .poll(() => entriesOf(units).map((entry) => entry.unit))
    .toEqual(["rpm", "Nm", "mbar"]);
  await expect(refused).toHaveCount(0);
});

test("a unit nothing states any longer closes its panel and the tab says so, but not while a file does not load", async ({
  page,
  vocabularyGui,
}) => {
  const pump = join(vocabularyGui.directory, PUMP);
  const before = driftIn(vocabularyGui.directory, PUMP, "PumpSpeed", "RPM");
  const drifted = readFileSync(pump);
  await page.goto(vocabularyGui.address);
  await page.getByRole("link", { name: "Units" }).click();
  await page
    .getByRole("row", { name: "RPM", exact: true })
    .click({ timeout: CHANGE_ANALYSIS_WAIT_MS });
  const panel = page.getByRole("complementary", { name: "RPM" });
  const picker = panel.getByRole("combobox", { name: "Rename RPM to" });
  await expect(picker).toBeVisible();
  await expect(page).toHaveURL(/\?view=units&unit=RPM$/);
  const bookmark = page.url();

  // Saved half-edited, as an editor saves a file being typed into: nothing that loads states RPM,
  // but the file that does not load may, and the panel stays, naming it.
  writeFileSync(pump, drifted.subarray(0, Math.floor(drifted.length / 2)));
  await expect(panel.getByRole("alert")).toContainText("pump.ddd.json", {
    timeout: CHANGE_ANALYSIS_WAIT_MS,
  });
  await expect(page).toHaveURL(/\?view=units&unit=RPM$/);
  writeFileSync(pump, drifted);
  await expect(picker).toBeVisible({ timeout: CHANGE_ANALYSIS_WAIT_MS });

  // Renamed back from outside: nothing states RPM any longer, and its panel closes, saying so.
  writeFileSync(pump, before);
  const gone = page
    .getByRole("status")
    .filter({ hasText: "RPM is no longer stated or listed in the open project." });
  await expect(gone).toBeVisible({ timeout: CHANGE_ANALYSIS_WAIT_MS });
  await expect(panel).toHaveCount(0);
  await expect(page).toHaveURL(/\?view=units$/);
  // Its row goes too, in an answer of its own, and the rows under it move up.
  await expect(page.getByRole("row", { name: "RPM", exact: true })).toHaveCount(0);

  // Another unit selected, the banner has said what it had to.
  await page.getByRole("row", { name: "rpm", exact: true }).click();
  await expect(page.getByRole("complementary", { name: "rpm" })).toBeVisible();
  await expect(gone).toHaveCount(0);

  // An address naming it from before - a bookmark - is answered the same way.
  await page.goto(bookmark);
  await expect(gone).toBeVisible();
  await expect(page.getByRole("complementary", { name: "RPM" })).toHaveCount(0);
  await expect(page).toHaveURL(/\?view=units$/);
});

/** What the Units tab says when an Apply is refused because a file changed under its preview. */
const STALE =
  "A file changed on disk, so nothing was written. The page now shows the files as they are.";

test("an adopt refused because its units file now exists says so in the banner, which goes once the units are read again", async ({
  page,
  gui,
}) => {
  const adopted = join(gui.directory, UNITS);
  const project = join(gui.directory, "demo.ddd.json");
  const before = readFileSync(project);
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units" }).click();
  await expect(page.getByText("5 units · no units file")).toBeVisible();
  const banner = page.getByRole("status").filter({ hasText: "This project has no units file" });
  await banner.getByRole("button", { name: "Show changes" }).click();
  const preview = page.getByRole("complementary", { name: "Adopt a vocabulary" });
  await expect(preview.getByText("Changes 2 files: demo.ddd.json, units.ddd.json")).toBeVisible();

  // A units file made by hand between the preview and the press. The project does not include it,
  // so the watcher has nothing to notice, and the page still holds a preview that creates a file
  // which now exists.
  const written = `${JSON.stringify({ units: [{ unit: "ms", description: "milliseconds" }] })}\n`;
  writeFileSync(adopted, written);

  // Once that file is there the server offers no adoption (`ddd.lsp.units.adoption` refuses to
  // write over it), so the banner, the refusal in it, goes as soon as the page reads the units
  // again - which it does the moment its Apply is answered, and again as the revision the refusal
  // asks for lands (`Session._refused`), each a few tens of milliseconds after the refusal is
  // drawn: a window that polling finds only by luck. Every read of the units is held until the
  // refusal has been seen: those after it go straight through.
  const release = await held(page, "/api/units", { every: true });
  try {
    await preview.getByRole("button", { name: "Adopt 5 units" }).click();
    await expect(banner.getByText(STALE, { exact: true })).toBeVisible();
    // Nothing was written: the project does not include the file, and the file is the reader's.
    expect(readFileSync(project).equals(before)).toBe(true);
    expect(readFileSync(adopted, "utf8")).toBe(written);
  } finally {
    release();
  }
  await expect(banner).toHaveCount(0);
  await expect(preview).toHaveCount(0);
  await expect(page.getByText("5 units · no units file")).toBeVisible();
});

test("an adopt whose plan the server fails on when asked again, once the adopt was refused, offers nothing to press", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units" }).click();
  const banner = page.getByRole("status").filter({ hasText: "This project has no units file" });
  const adopt = banner.getByRole("button", { name: "Adopt 5 units" });
  await expect(adopt).toBeEnabled();

  // From here on the server fails the adopt, and the plan the tab asks again once it is answered:
  // the query keeps the plan it had, whose fingerprints the server would refuse.
  const edits = await failing(page, "/api/edit", "http");
  const plans = await failing(page, "/api/unit-plan", "http");
  await adopt.click();
  await expect.poll(plans).toBeGreaterThanOrEqual(1);
  // Beside its plan's own refusal, the banner offers nothing to press (`offerShown`), the refusal
  // of the adopt said in it.
  await expect(banner.getByText(`The change was refused: ${SERVER_FAILED}`)).toBeVisible();
  await expect(adopt).toHaveCount(0);
  await expect(banner.getByRole("button", { name: "Show changes" })).toHaveCount(0);
  expect(edits()).toBe(1);
});

test("an adopt refused leaves no sentence behind it, and an adoption offered again starts with none", async ({
  page,
  gui,
}) => {
  const adopted = join(gui.directory, UNITS);
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units" }).click();
  await expect(page.getByText("5 units · no units file")).toBeVisible();
  const banner = page.getByRole("status").filter({ hasText: "This project has no units file" });
  await banner.getByRole("button", { name: "Show changes" }).click();
  const preview = page.getByRole("complementary", { name: "Adopt a vocabulary" });
  await expect(preview.getByText("Changes 2 files: demo.ddd.json, units.ddd.json")).toBeVisible();

  // Refused because a units file was made by hand meanwhile, as the journey above: every read of
  // the units held until the sentence is seen, then the banner goes with the offer.
  writeFileSync(adopted, `${JSON.stringify({ units: [{ unit: "ms", description: "ms" }] })}\n`);
  const release = await held(page, "/api/units", { every: true });
  try {
    await preview.getByRole("button", { name: "Adopt 5 units" }).click();
    await expect(banner.getByText(STALE, { exact: true })).toBeVisible();
  } finally {
    release();
  }
  await expect(banner).toHaveCount(0);

  // The hand-made file taken away again, and a stamp moved so that a revision reads the units
  // anew: the adoption is offered once more, an offer of its own, and its banner says nothing of
  // the refusal of the one before.
  rmSync(adopted);
  restamp(gui.directory, CONTROLLER);
  await expect(banner.getByRole("button", { name: "Adopt 5 units" })).toBeVisible({
    timeout: CHANGE_ANALYSIS_WAIT_MS,
  });
  await expect(banner.getByText(STALE, { exact: true })).toHaveCount(0);
});

test("the units tab says it is reading the project's units until they are read", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  // The canvas drawn, so that no tab has asked for the units yet: the first `/api/units` is the
  // Units tab's own (only `UnitsPage`, `UnitPanel`, `TypePanel` and `VariablePanel` ask for them),
  // and held, it is the read this journey is about.
  await expect(page.getByRole("button", { name: "Controller", exact: true })).toBeVisible();
  const reading = page.getByText("Reading the project's units…", { exact: true });
  const summary = page.getByText("5 units · no units file", { exact: true });
  const release = await held(page, "/api/units");
  try {
    await page.getByRole("link", { name: "Units", exact: true }).click();
    // The line stands alone: nothing of the tab is drawn until the units are read.
    await expect(reading).toBeVisible();
    await expect(page.getByRole("grid", { name: "Units" })).toHaveCount(0);
    await expect(summary).toHaveCount(0);
  } finally {
    release();
  }
  await expect(summary).toBeVisible();
  await expect(reading).toHaveCount(0);
});

test("the units failing to load leave the server's own error, with no table", async ({
  page,
  gui,
}) => {
  const failed = await failing(page, "/api/units", "http");
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units", exact: true }).click();
  // A first read that fails shows the error alone, as the server worded it (`UnitsPage`): the tab
  // keeps no earlier answer to draw a table from, and says no more than it knows.
  await expect(page.getByRole("alert")).toHaveText(SERVER_FAILED);
  await expect(page.getByText(/ units · /)).toHaveCount(0);
  await expect(page.getByRole("grid", { name: "Units" })).toHaveCount(0);
  await expect(
    page.getByRole("status").filter({ hasText: "This project has no units file" }),
  ).toHaveCount(0);
  expect(failed()).toBeGreaterThanOrEqual(1);
});

test("a unit's panel says it is reading the unit until it is read", async ({ page, gui }) => {
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units", exact: true }).click();
  const row = page.getByRole("row", { name: "ms", exact: true });
  await expect(row).toBeVisible();
  // The unit's own read alone: the list is read already, and `/api/units` is another path.
  const release = await held(
    page,
    (url) => url.pathname === "/api/unit" && url.searchParams.get("name") === "ms",
  );
  const panel = page.getByRole("complementary", { name: "ms", exact: true });
  const reading = panel.getByText("Reading ms…", { exact: true });
  const renaming = panel.getByRole("combobox", { name: "Rename ms to" });
  try {
    await row.click();
    await expect(reading).toBeVisible();
    await expect(renaming).toHaveCount(0);
  } finally {
    release();
  }
  // The demo has no units file, so the panel's line is the places alone.
  await expect(panel.getByText("stated in 1 place, 1 file", { exact: true })).toBeVisible();
  await expect(reading).toHaveCount(0);
  await expect(renaming).toBeVisible();
});

test("a unit's panel whose unit fails to load says why, beside the table", async ({
  page,
  gui,
}) => {
  // The pathname is exact: `/api/units`, which draws the table, and `/api/unit-plan` go through.
  const failed = await failing(page, "/api/unit", "http");
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units", exact: true }).click();
  const row = page.getByRole("row", { name: "ms", exact: true });
  await row.click();

  const panel = page.getByRole("complementary", { name: "ms", exact: true });
  await expect(panel.getByRole("heading", { name: "ms" })).toBeVisible();
  await expect(panel.getByRole("alert")).toHaveText(SERVER_FAILED);
  await expect(panel.getByRole("combobox", { name: "Rename ms to" })).toHaveCount(0);
  // The table stays beside it, and the failure is not the unit's going: that is `not-found`, and
  // the server's answer here is `internal`.
  await expect(row).toBeVisible();
  await expect(
    page
      .getByRole("status")
      .filter({ hasText: "ms is no longer stated or listed in the open project." }),
  ).toHaveCount(0);
  expect(failed()).toBeGreaterThanOrEqual(1);
});

test("a unit's panel whose read of the units fails on a new revision says why, beside the table the tab keeps", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units", exact: true }).click();
  const row = page.getByRole("row", { name: "ms", exact: true });
  await row.click();
  const panel = page.getByRole("complementary", { name: "ms", exact: true });
  await expect(panel.getByRole("combobox", { name: "Rename ms to" })).toBeVisible();

  // Every read of the units fails from here, and the restamp makes a new revision at once: the
  // tab keeps its table under its alert (kept.spec.ts), and the unit's own read goes through.
  const failed = await failing(page, "/api/units", "http");
  restamp(gui.directory, CONTROLLER);
  await expect(panel.getByRole("alert")).toHaveText(SERVER_FAILED, {
    timeout: CHANGE_ANALYSIS_WAIT_MS,
  });
  await expect(panel.getByText("Reading ms…")).toHaveCount(0);
  await expect(row).toBeVisible();
  expect(failed()).toBeGreaterThanOrEqual(1);
});

test("a units file listing no unit has the units in use adopted into it, and nothing else written", async ({
  page,
  copiedGui,
}) => {
  // examples/vocabulary with its units file emptied before the server starts. The project includes
  // the file already, so adopting fills it (`adopt_units`'s `into`): nothing is created and no
  // include is added.
  const gui = await copiedGui("vocabulary", (directory) => {
    writeFileSync(join(directory, UNITS), '{ "units": [] }\n', "utf8");
  });
  const units = join(gui.directory, UNITS);
  const project = join(gui.directory, "project.ddd.json");
  const projectBefore = readFileSync(project);
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units", exact: true }).click();
  // A project with a units file is opted in to the check, so each unit it states is outside it.
  await expect(page.getByText("3 units · 3 not in the vocabulary", { exact: true })).toBeVisible();

  // The sentence for a units file that lists nothing, not the one for a project with no file
  // (`adoptionSentence`).
  const banner = page.getByRole("status").filter({ hasText: "No unit this project states" });
  await expect(
    banner.getByText(
      "No unit this project states is in its vocabulary. Adopting lists the 3 units in use in a units file: nothing is reported that is not reported today.",
      { exact: true },
    ),
  ).toBeVisible();
  await banner.getByRole("button", { name: "Show changes" }).click();
  const preview = page.getByRole("complementary", { name: "Adopt a vocabulary" });
  await expect(preview.getByText("Changes 1 file: units.ddd.json", { exact: true })).toBeVisible();
  await expect(preview.getByText("units.ddd.json, new")).toHaveCount(0);
  await preview.getByRole("button", { name: "Adopt 3 units" }).click();

  // The units in use, in code point order, each with an empty description; nothing else written.
  await expect
    .poll(() => entriesOf(units))
    .toEqual(["Nm", "kPa", "rpm"].map((unit) => ({ unit, description: "" })));
  expect(readFileSync(project).equals(projectBefore)).toBe(true);
  await expect(page.getByText("3 units · all in the vocabulary", { exact: true })).toBeVisible({
    timeout: CHANGE_ANALYSIS_WAIT_MS,
  });
  await expect(banner).toHaveCount(0);
  await expect(preview).toHaveCount(0);
});

/** Every `unit` key taken out of the named files of a copy, wherever it is written: on a
 * declaration, a scalar type or a structure member. Rewritten whole, as `typeCurveA` (demo.ts)
 * rewrites a file whose shape changes: a line taken out by text would leave a comma behind where
 * the unit was the last key of its object (Sample_t's `timestamp`). */
function stateNoUnit(directory: string, files: readonly string[]): void {
  const stripped = (value: unknown): unknown => {
    if (Array.isArray(value)) return value.map(stripped);
    if (value === null || typeof value !== "object") return value;
    return Object.fromEntries(
      Object.entries(value)
        .filter(([key]) => key !== "unit")
        .map(([key, inner]) => [key, stripped(inner)]),
    );
  };
  for (const file of files) {
    const path = join(directory, file);
    const text = JSON.stringify(stripped(JSON.parse(readFileSync(path, "utf8"))), null, 2);
    writeFileSync(path, `${text}\n`, "utf8");
  }
}

test("a project stating no unit is told there is nothing to adopt, and offered nothing to press", async ({
  page,
  copiedGui,
}) => {
  // examples/structures states a unit in two files only: degC (sensing.ddd.json's InletTemperature
  // and types.ddd.json's Temperature_t) and ms (Sample_t's `timestamp` member). Without them it
  // states none, and has no units file.
  const gui = await copiedGui("structures", (directory) => {
    stateNoUnit(directory, ["sensing.ddd.json", "types.ddd.json"]);
  });
  // Every ask for a plan, recorded from the start: the page must make none. A listener intercepts
  // nothing, so it leaves no request hanging into the teardown (P19b-7).
  const asked: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === "/api/unit-plan") asked.push(request.url());
  });
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units", exact: true }).click();
  await expect(page.getByText("0 units · no units file", { exact: true })).toBeVisible();

  const banner = page.getByRole("status").filter({ hasText: "This project has no units file" });
  await expect(banner).toHaveText(
    "This project has no units file, so no unit is checked against a vocabulary. It states no unit, so there is nothing to adopt.",
  );
  // `AdoptBannerView` draws its buttons only under a plan, and `adoptionAsked` asks none for 0.
  await expect(banner.getByRole("button", { name: "Show changes" })).toHaveCount(0);
  await expect(banner.getByRole("button", { name: /^Adopt/ })).toHaveCount(0);

  // A plan the page asked for would be asked as the tab opened, and refused a few tens of
  // milliseconds later - after the assertions above had passed: the banner's whole text is read
  // before the refusal joins it. The reader leaves the tab, and whatever it asked for on its way
  // in has been asked by then.
  await page.getByRole("link", { name: "Table", exact: true }).click();
  await expect(page.getByRole("grid", { name: "Components" })).toBeVisible();
  expect(asked).toEqual([]);
});

test("a removal the server fails on says so in its words, is offered again, and is sent once", async ({
  page,
  vocabularyGui,
}) => {
  const units = join(vocabularyGui.directory, UNITS);
  const before = readFileSync(units);
  await page.goto(vocabularyGui.address);
  await page.getByRole("link", { name: "Units", exact: true }).click();
  await page.getByRole("row", { name: "degC", exact: true }).click();
  // degC is listed and stated by nothing, so its panel offers its removal.
  const panel = page.getByRole("complementary", { name: "degC", exact: true });
  const removing = panel.getByRole("region", { name: "Remove from the vocabulary" });
  await expect(removing.getByText("Changes 1 file: units.ddd.json", { exact: true })).toBeVisible();

  // The page's only request to `/api/edit` is an Apply's POST, which is never sent again.
  const failed = await failing(page, "/api/edit", "http");
  const remove = removing.getByRole("button", { name: "Remove from the vocabulary" });
  await remove.click();
  // The server's own words behind `refusalOf`'s prefix, drawn by `Outcome` above the plan, which
  // is asked for again.
  await expect(removing.getByRole("status")).toHaveText(`The change was refused: ${SERVER_FAILED}`);
  // A guard against a write by another path: the POST is answered by `failing`, not the server.
  expect(readFileSync(units).equals(before)).toBe(true);
  expect(entriesOf(units).map((entry) => entry.unit)).toContain("degC");
  expect(failed()).toBe(1);
  // The refusal does not take the removal away: it is offered again once the plan is.
  await expect(remove).toBeVisible();
  await expect(remove).toBeEnabled();
});

test("a removal whose plan the server fails on when asked again, once its apply was refused, offers nothing to press beside the refusal", async ({
  page,
  vocabularyGui,
}) => {
  await page.goto(vocabularyGui.address);
  await page.getByRole("link", { name: "Units", exact: true }).click();
  await page.getByRole("row", { name: "degC", exact: true }).click();
  const panel = page.getByRole("complementary", { name: "degC", exact: true });
  const removing = panel.getByRole("region", { name: "Remove from the vocabulary" });
  const plan = removing.getByText("Changes 1 file: units.ddd.json", { exact: true });
  await expect(plan).toBeVisible();

  // From here on the server fails the Apply, and the plan the panel asks again once the Apply is
  // answered: the query keeps the plan it had, whose fingerprints the server would refuse.
  const edits = await failing(page, "/api/edit", "http");
  const plans = await failing(page, "/api/unit-plan", "http");
  const remove = removing.getByRole("button", { name: "Remove from the vocabulary" });
  await remove.click();
  await expect(removing.getByRole("status")).toHaveText(`The change was refused: ${SERVER_FAILED}`);
  await expect.poll(plans).toBeGreaterThanOrEqual(1);
  // Beside its plan's own refusal, a write offers nothing to apply (`offerShown`): neither the
  // plan kept from before nor its button, the refusal of the Apply said over it.
  await expect(remove).toHaveCount(0);
  await expect(plan).toHaveCount(0);
  // Once every query the Apply asked again has answered, the panel takes a choice again: still
  // nothing to press, and still the one sentence.
  await expect(panel.getByRole("textbox", { name: "Description" })).toBeEnabled();
  await expect(remove).toHaveCount(0);
  await expect(removing.getByRole("status")).toHaveText(`The change was refused: ${SERVER_FAILED}`);
  expect(edits()).toBe(1);
});

test("a rename the plan refuses says why in the panel, and offers nothing to apply", async ({
  page,
  gui,
}) => {
  const controller = join(gui.directory, CONTROLLER);
  const before = readFileSync(controller);
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units", exact: true }).click();
  await page.getByRole("row", { name: "ms", exact: true }).click();
  const panel = page.getByRole("complementary", { name: "ms", exact: true });
  const renaming = panel.getByRole("region", { name: "Rename" });
  const picker = renaming.getByRole("combobox", { name: "Rename ms to" });

  // A spelling with a space around it: the plan the server is asked for is refused, in its own
  // words (`ddd.lsp.units._spelling`), and the panel draws that refusal where the plan would be.
  await typedIntoChooser(picker, " x");
  await picker.press("Enter");
  await expect(renaming.getByRole("status")).toHaveText("' x' has spaces around it");
  await expect(renaming.getByRole("button", { name: /^Apply to/ })).toHaveCount(0);
  expect(readFileSync(controller).equals(before)).toBe(true);
});

test("a unit listed twice is flagged by its chip, and its panel says it is already declared", async ({
  page,
  copiedGui,
}) => {
  // examples/vocabulary with rpm listed a second time in its units file, before the server starts.
  const gui = await copiedGui("vocabulary", (directory) => {
    const path = join(directory, UNITS);
    const file = JSON.parse(readFileSync(path, "utf8")) as {
      units: { unit: string; description: string }[];
    };
    file.units.push({ unit: "rpm", description: "listed a second time" });
    writeFileSync(path, `${JSON.stringify(file, null, 2)}\n`, "utf8");
  });
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units", exact: true }).click();
  await expect(page.getByText("4 units · all in the vocabulary", { exact: true })).toBeVisible();

  // A unit with a finding comes first, and its row draws the check's name: the only chip on the
  // page (`findingCheck`).
  await expect(page.getByRole("rowheader").first()).toHaveText("rpm");
  const row = page.getByRole("row", { name: "rpm", exact: true });
  await expect(row.locator(".chip")).toHaveText("duplicate-unit");
  await expect(page.locator(".chip")).toHaveCount(1);

  await row.click();
  const panel = page.getByRole("complementary", { name: "rpm", exact: true });
  await expect(panel.getByRole("listitem")).toHaveText([
    "duplicate-unit error unit 'rpm' is already declared",
  ]);
});

test("a wheel notch while the rename's list is open keeps what was typed, and the keys after it", async ({
  page,
  gui,
}) => {
  // Short enough that the panel scrolls: the field sits below the fold, and a notch moves the
  // page under it.
  await page.setViewportSize({ width: 1280, height: 420 });
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units" }).click();
  await page.getByRole("row", { name: "ms", exact: true }).click();
  const unit = page.getByRole("complementary", { name: "ms" });
  const rename = unit.getByRole("combobox", { name: "Rename ms to" });
  await rename.scrollIntoViewIfNeeded();
  await rename.click();
  await rename.press("Control+a");
  await rename.pressSequentially("km");
  await expect(page.getByRole("listbox")).toBeVisible();
  await page.mouse.move(640, 200);
  await page.mouse.wheel(0, -100);
  // The notch closed the list, so that what follows tests the keys after a close.
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await rename.pressSequentially("/h");
  await expect(rename).toHaveValue("km/h");
  await rename.press("Enter");
  await expect(rename).toHaveValue("km/h");
  // What is planned is for km/h, not for what the field read before the notch.
  await unit.getByRole("button", { name: "Show changes" }).click();
  await expect(unit.locator(".hunk .added").first()).toContainText('"unit": "km/h"');
  // Escape and leaving the field are still the end of what was typed, with the list closed by a
  // scroll as with it open.
  const scrolled = async () => {
    await page.mouse.wheel(0, -100);
    await page.mouse.wheel(0, 100);
    await expect(page.getByRole("listbox")).toHaveCount(0);
  };
  await rename.press("End");
  await rename.pressSequentially("zz");
  await expect(rename).toHaveValue("km/hzz");
  await scrolled();
  await expect(rename).toHaveValue("km/hzz");
  await rename.press("Escape");
  await expect(rename).toHaveValue("km/h");
  await rename.press("End");
  await rename.pressSequentially("yy");
  await scrolled();
  await expect(rename).toHaveValue("km/hyy");
  await rename.press("Tab");
  await expect(rename).toHaveValue("km/h");
});

test("a place of a unit's panel leads to the variable that states the unit there (16:M22)", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units" }).click();
  await page.getByRole("row", { name: "ms", exact: true }).click();
  const panel = page.getByRole("complementary", { name: "ms" });
  const places = panel.getByRole("grid", { name: "Where ms is stated" });
  await expect(places.getByRole("row")).toHaveCount(2);
  const [row] = await places.getByRole("link").all();
  const name = (await row?.innerText()) ?? "";
  await row?.click();
  await expect(page).toHaveURL(new RegExp(`variable=${name}`));
  await expect(page.getByRole("complementary", { name })).toBeVisible();
});
