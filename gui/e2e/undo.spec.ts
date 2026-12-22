import { chmodSync, existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { Page } from "@playwright/test";
import {
  CONTROLLER,
  chooseUnit,
  drift,
  driftIn,
  failing,
  held,
  openPanel,
  placed,
  renameValueA,
  SERVER_FAILED,
  typedIntoChooser,
  UNITS,
} from "./demo";
import {
  CHANGE_ANALYSIS_WAIT_MS,
  caughtUpAfter,
  changedAndAnalysed,
  expect,
  type Gui,
  test,
} from "./fixtures";

/** The strip the Undo button opens. */
function strip(page: Page) {
  return page.getByRole("region", { name: "Undo" });
}

test("a unit settled from a panel is put back exactly as the file was", async ({ page, gui }) => {
  // `drift` answers the file as it was before it drifted - which is what settling gives it
  // back, and so what the undo has to take away again.
  const agreed = await changedAndAnalysed(gui, () => drift(gui.directory));
  await page.goto(gui.address);
  await expect(page.getByLabel("SensorHub to Controller: 2 variables, error")).toBeVisible();
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("button", { name: "Set the unit of ValueA" }).click();
  const panel = page.getByRole("complementary", { name: "ValueA" });
  await caughtUpAfter(page, gui, () =>
    panel.getByRole("button", { name: "Apply to 1 file" }).click(),
  );
  await expect.poll(() => readFileSync(join(gui.directory, CONTROLLER)).equals(agreed)).toBe(true);

  const undo = page.getByRole("button", { name: "Undo the unit of ValueA" });
  await expect(undo).toBeVisible();
  await undo.click();
  await expect(strip(page).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  await strip(page).getByRole("button", { name: "Show changes" }).click();
  await expect(strip(page).getByText('+ "unit": "rpm",')).toBeVisible();
  await strip(page).getByRole("button", { name: "Put back 1 file" }).click();

  // The drifted file again, and the disagreement with it; nothing left to undo.
  await expect
    .poll(() => readFileSync(join(gui.directory, CONTROLLER)).toString())
    .toContain('"unit": "rpm"');
  await expect(undo).toBeHidden();
  await page.getByRole("button", { name: "DemoDevice" }).click();
  await expect(page.getByLabel("SensorHub to Controller: 2 variables, error")).toBeVisible({
    timeout: CHANGE_ANALYSIS_WAIT_MS,
  });
});

test("Put back pressed from the keyboard leaves the focus on the page's heading", async ({
  page,
  gui,
}) => {
  const panel = await openPanel(page, gui.address, "ValueA");
  await chooseUnit(page, "rpm");
  await caughtUpAfter(page, gui, () =>
    panel.getByRole("button", { name: "Apply to 2 files" }).click(),
  );
  const undo = page.getByRole("button", { name: "Undo the unit of ValueA" });
  await undo.click();
  // Put back, and the Undo control beside it, are disabled while the files are put back, and the
  // strip closes after: the focus goes to the heading they stand beside.
  await strip(page).getByRole("button", { name: "Put back 2 files" }).focus();
  await page.keyboard.press("Enter");
  await expect(undo).toBeHidden();
  await expect(page.getByRole("heading", { name: "Controller", level: 1 })).toBeFocused();
  // And the heading says what was put back, as it said what Apply wrote.
  await expect(page.locator(".heading").getByRole("status")).toHaveText(
    "Undid the unit of ValueA, putting back 2 files: controller.ddd.json, sensor_hub.ddd.json.",
    { timeout: CHANGE_ANALYSIS_WAIT_MS },
  );
});

test("an adopted vocabulary is taken away again, file and include", async ({ page, gui }) => {
  const adopted = join(gui.directory, UNITS);
  const described = readFileSync(join(gui.directory, "demo.ddd.json"));
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Units" }).click();
  const banner = page.getByRole("status").filter({ hasText: "This project has no units file" });
  await caughtUpAfter(page, gui, () =>
    banner.getByRole("button", { name: "Adopt 5 units" }).click(),
  );
  await expect.poll(() => existsSync(adopted)).toBe(true);

  const undo = page.getByRole("button", { name: "Undo the vocabulary adopted" });
  await undo.click();
  // The file it takes away is counted apart from the one it puts back, as the heading says them
  // once the undo is answered.
  await expect(
    strip(page).getByText("Puts back 1 file: demo.ddd.json, and removes 1 file: units.ddd.json", {
      exact: true,
    }),
  ).toBeVisible();
  await strip(page).getByRole("button", { name: "Show changes" }).click();
  await expect(strip(page).getByText("units.ddd.json, removed")).toBeVisible();
  await strip(page).getByRole("button", { name: "Put back 1 file and remove 1 file" }).click();

  await expect.poll(() => existsSync(adopted)).toBe(false);
  expect(readFileSync(join(gui.directory, "demo.ddd.json")).equals(described)).toBe(true);
  await expect(page.getByText("5 units · no units file")).toBeVisible({
    timeout: CHANGE_ANALYSIS_WAIT_MS,
  });
  // The heading says what the undo did to each file, in the strip's own word for the one it took
  // away.
  await expect(page.locator(".heading").getByRole("status")).toHaveText(
    "Undid the vocabulary adopted, putting back 1 file: demo.ddd.json, and removing 1 file: units.ddd.json.",
  );
});

test("an undo of an edit whose file was changed by hand is refused, and the edit leaves the stack once the strip says so", async ({
  page,
  gui,
}) => {
  await changedAndAnalysed(gui, () => drift(gui.directory));
  await page.goto(gui.address);
  await expect(page.getByLabel("SensorHub to Controller: 2 variables, error")).toBeVisible();
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("button", { name: "Set the unit of ValueA" }).click();
  const panel = page.getByRole("complementary", { name: "ValueA" });
  await panel.getByRole("button", { name: "Apply to 1 file" }).click();
  const undo = page.getByRole("button", { name: "Undo the unit of ValueA" });
  await expect(undo).toBeVisible();

  // Saved from outside, the file the edit wrote is somebody else's now: the edit can never be
  // put back as that file stands, and the server takes it off the stack, which the strip says.
  driftIn(gui.directory, CONTROLLER, "ValueA", "kPa");
  await undo.click();
  // Nothing is left to undo once the state says so, and the control says that for as long as the
  // strip says why - asked only then, the sentence is the one the strip holds, not the preview's
  // own refusal drawn a moment before the state moved.
  const nothing = page.getByRole("button", { name: "Nothing left to undo" });
  await expect(nothing).toHaveAttribute("aria-expanded", "true");
  await expect(strip(page).getByRole("status")).toHaveText(
    "controller.ddd.json changed on disk since it was written, so the unit of ValueA can no " +
      "longer be undone. Nothing was put back; the page shows the files as they are.",
  );
  await expect(strip(page).getByRole("button", { name: /^Put back/ })).toHaveCount(0);

  // Nothing was written, and closing the strip takes the sentence and the control away.
  expect(readFileSync(join(gui.directory, CONTROLLER)).toString()).toContain('"kPa"');
  await nothing.click();
  await expect(strip(page)).toHaveCount(0);
  await expect(nothing).toHaveCount(0);
  await expect(undo).toHaveCount(0);
});

test("an edit whose file was saved from outside leaves the stack, and the strip offers the one before it without being closed", async ({
  page,
  gui,
}) => {
  // The first edit: ValueA's unit settled from Controller's panel, controller.ddd.json alone.
  await settledAndAnalysed(page, gui);
  // The second, of other files: the vocabulary adopted from the Units tab.
  await page.getByRole("button", { name: "DemoDevice" }).click();
  await page.getByRole("link", { name: "Units" }).click();
  const banner = page.getByRole("status").filter({ hasText: "This project has no units file" });
  await banner.getByRole("button", { name: /^Adopt \d+ units$/ }).click();
  const undo = page.getByRole("button", { name: "Undo the vocabulary adopted" });
  await expect(undo).toBeVisible();
  await expect(page.locator(".updating-status")).toHaveText(/^Wrote 2 files for the vocabulary/);

  // Saved from outside, a file the second edit wrote is somebody else's now. The page has caught
  // up with the save before the strip is opened: its revision, landing later, would have the strip
  // ask for the first edit's preview again, and withdraw its Put back meanwhile.
  const description = join(gui.directory, "demo.ddd.json");
  await caughtUpAfter(page, gui, () =>
    writeFileSync(description, `${readFileSync(description, "utf8")}\n`),
  );
  await undo.click();
  // The edit before it is the one to undo now, offered whole in the strip still open, under the
  // sentence that says why the other went - asked once the state names the next, so that it is
  // the sentence the strip holds, not the preview's own refusal drawn a moment before.
  await expect(page.getByRole("button", { name: "Undo the unit of ValueA" })).toBeVisible();
  await expect(strip(page).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  await expect(strip(page).getByRole("status")).toHaveText(
    "demo.ddd.json changed on disk since it was written, so the vocabulary adopted can no " +
      "longer be undone. Nothing was put back; the page shows the files as they are.",
  );
  await strip(page).getByRole("button", { name: "Put back 1 file" }).click();

  // Put back as an undo of it always was; the vocabulary, taken off and not undone, stays.
  await expect.poll(() => unitOfValueA(gui)).toBe("rpm");
  expect(existsSync(join(gui.directory, UNITS))).toBe(true);
  await expect(page.getByRole("button", { name: /^Undo / })).toHaveCount(0);
});

test("a revision landing while an edit's preview is on its way asks it no second time, and its going is said once", async ({
  page,
  gui,
}) => {
  // The newest revision the page has read of the state, from its own answers.
  let newest = 0;
  page.on("response", (response) => {
    if (new URL(response.url()).pathname !== "/api/state") return;
    response
      .json()
      .then((body: { revision: number }) => {
        newest = Math.max(newest, body.revision);
      })
      .catch(() => undefined);
  });
  // Two edits, as above: ValueA's unit settled, then the vocabulary adopted.
  await settledAndAnalysed(page, gui);
  await page.getByRole("button", { name: "DemoDevice" }).click();
  await page.getByRole("link", { name: "Units" }).click();
  const banner = page.getByRole("status").filter({ hasText: "This project has no units file" });
  await banner.getByRole("button", { name: /^Adopt \d+ units$/ }).click();
  const undo = page.getByRole("button", { name: "Undo the vocabulary adopted" });
  await expect(undo).toBeVisible();
  await expect(page.locator(".updating-status")).toHaveText(/^Wrote 2 files for the vocabulary/);

  // The first preview of edit 2 held on its way; any later one answered as the server answers an
  // edit it has taken off already, refused as no longer on top. A revision lands while the preview
  // is held: what the journey above keeps from happening by catching up with its save before it
  // opens the strip, made to happen here on purpose.
  const release = await held(page, "/api/undo");
  let asked = 0;
  await page.route(
    (url) => url.pathname === "/api/undo" && url.searchParams.get("at") === "2",
    async (route) => {
      if (route.request().method() !== "GET") {
        await route.fallback();
        return;
      }
      asked += 1;
      if (asked === 1) {
        await route.fallback();
        return;
      }
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({ error: "stale", message: "edit 2 is not the one to undo any more" }),
      });
    },
  );
  try {
    await undo.click();
    await expect(strip(page).getByText("Reading the files…", { exact: true })).toBeVisible();
    // Saved from outside: the revision that reads the save lands while the preview is held.
    const before = newest;
    const description = join(gui.directory, "demo.ddd.json");
    writeFileSync(description, `${readFileSync(description, "utf8")}\n`);
    await expect.poll(() => newest, { timeout: CHANGE_ANALYSIS_WAIT_MS }).toBeGreaterThan(before);
  } finally {
    release();
  }
  // The held preview, let through, takes edit 2 off; the edit before it is offered, and the
  // strip says once why edit 2 went - in the take-off's words alone.
  await expect(page.getByRole("button", { name: "Undo the unit of ValueA" })).toBeVisible();
  await expect(strip(page).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  await expect(strip(page).getByRole("status").locator("p")).toHaveText([
    "demo.ddd.json changed on disk since it was written, so the vocabulary adopted can no " +
      "longer be undone. Nothing was put back; the page shows the files as they are.",
  ]);
  expect(asked).toBe(1);
});

test("an edit's preview on its way while the strip is closed and opened again, a revision between, is asked once", async ({
  page,
  gui,
}) => {
  await settledAndAnalysed(page, gui);
  // Every preview the page asks, counted as it leaves.
  let asked = 0;
  page.on("request", (request) => {
    if (request.method() === "GET" && new URL(request.url()).pathname === "/api/undo") asked += 1;
  });
  const undo = page.getByRole("button", { name: "Undo the unit of ValueA" });
  // The first preview held on its way while the reader closes the strip, a revision lands, and the
  // reader opens it again: the strip asks the same edit under a new key, and gets that answer.
  const release = await held(page, "/api/undo");
  try {
    await undo.click();
    await expect(strip(page).getByText("Reading the files…", { exact: true })).toBeVisible();
    await undo.click();
    await expect(strip(page)).toHaveCount(0);
    await revisionLanded(page, gui);
    await undo.click();
    await expect(strip(page)).toBeVisible();
  } finally {
    release();
  }
  // The one answer, let through, offers the edit whole; no second request left for it.
  await expect(strip(page).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  expect(asked).toBe(1);
});

test("two edits of one file saved from outside both leave the stack, each said in the strip", async ({
  page,
  gui,
}) => {
  // Both write Controller's file: its unit of ValueA settled, then its limits from the same panel.
  await settledAndAnalysed(page, gui);
  const panel = page.getByRole("complementary", { name: "ValueA" });
  await panel.getByRole("row", { name: /^limits/ }).click();
  await panel.getByLabel("Max").fill("50");
  await panel.getByRole("button", { name: /^Apply to/ }).click();
  const undo = page.getByRole("button", { name: "Undo the limits of ValueA" });
  await expect(undo).toBeVisible();

  // The one save refuses both: the second edit's undo, and then the first's, which would put the
  // file back to what it held before the second.
  driftIn(gui.directory, CONTROLLER, "ValueA", "kPa");
  await undo.click();
  // Once nothing is left, the strip says both, in the order they went: asked only then, neither
  // is a preview's own refusal drawn a moment before the state moved.
  await expect(page.getByRole("button", { name: "Nothing left to undo" })).toBeVisible();
  await expect(strip(page).getByRole("status").locator("p")).toHaveText([
    "controller.ddd.json changed on disk since it was written, so the limits of ValueA can no " +
      "longer be undone. Nothing was put back; the page shows the files as they are.",
    "controller.ddd.json changed on disk since it was written, so the unit of ValueA can no " +
      "longer be undone. Nothing was put back; the page shows the files as they are.",
  ]);
  await expect(strip(page).getByRole("button", { name: /^Put back/ })).toHaveCount(0);
  expect(unitOfValueA(gui)).toBe("kPa");
});

test("a window behind the server names the edit it asked to preview, once another window took it off", async ({
  page,
  gui,
}) => {
  // Two edits of Controller's file in this window: its unit of ValueA settled, then its limits.
  await settledAndAnalysed(page, gui);
  const panel = page.getByRole("complementary", { name: "ValueA" });
  await panel.getByRole("row", { name: /^limits/ }).click();
  await panel.getByLabel("Max").fill("50");
  await panel.getByRole("button", { name: /^Apply to/ }).click();
  const ours = page.getByRole("button", { name: "Undo the limits of ValueA" });
  await expect(ours).toBeVisible();

  // A second window on the same server, its strip open on the limits, every preview it asks for
  // held: whatever it asks is answered only once this window has emptied the stack.
  const other = await page.context().newPage();
  try {
    await other.goto(gui.address);
    const theirs = other.getByRole("button", { name: "Undo the limits of ValueA" });
    await expect(theirs).toBeVisible();
    const release = await held(other, "/api/undo", { every: true });
    try {
      await theirs.click();
      driftIn(gui.directory, CONTROLLER, "ValueA", "kPa");
      await ours.click();
      await expect(page.getByRole("button", { name: "Nothing left to undo" })).toBeVisible();
      await expect(strip(page).getByRole("status").locator("p")).toHaveCount(2);
    } finally {
      release();
    }
    // Answered now, the other window's preview is refused as of the edit it named, which it says
    // can no longer be undone, where a preview of whatever was on top would answer that nothing was
    // left and say nothing at all.
    await expect(other.getByRole("button", { name: "Nothing left to undo" })).toBeVisible();
    await expect(strip(other).getByRole("status")).toContainText(
      "edit 2 is not the one to undo any more, so the limits of ValueA can no longer be undone. " +
        "Nothing was put back; the page shows the files as they are.",
    );
  } finally {
    await other.close();
  }
});

test("an edit a newer one covered, back on top once another window undoes the newer, is offered whole", async ({
  page,
  gui,
}) => {
  // The first edit, in this window: ValueA's unit settled from Controller's panel.
  await settledAndAnalysed(page, gui);
  const other = await page.context().newPage();
  const analysedThere = analysedEdits(other);
  try {
    // A second window, its strip open on that edit, its preview held on its way while this window
    // makes a newer edit: the preview, let through then, is refused as no longer on top.
    await other.goto(gui.address);
    const theirs = other.getByRole("button", { name: "Undo the unit of ValueA" });
    await expect(theirs).toBeVisible();
    // Whether the second window ever draws that refusal, if only for a frame: covered, it goes
    // unsaid, and back on top it no longer holds.
    await other.evaluate(() => {
      const seen = window as unknown as { untrue: boolean };
      seen.untrue = false;
      new MutationObserver(() => {
        if (document.body.textContent?.includes("is not the one to undo any more")) {
          seen.untrue = true;
        }
      }).observe(document.body, { childList: true, subtree: true, characterData: true });
    });
    const release = await held(other, "/api/undo");
    const refused = other.waitForResponse(
      (response) => new URL(response.url()).pathname === "/api/undo" && response.status() === 409,
    );
    try {
      await theirs.click();
      const panel = page.getByRole("complementary", { name: "ValueA" });
      await panel.getByRole("row", { name: /^limits/ }).click();
      await panel.getByLabel("Max").fill("50");
      await panel.getByRole("button", { name: /^Apply to/ }).click();
      await expect(page.getByRole("button", { name: "Undo the limits of ValueA" })).toBeVisible();
      await expect(other.getByRole("button", { name: "Undo the limits of ValueA" })).toBeVisible();
    } finally {
      release();
    }
    // Refused before the newer edit goes, so that the strip holds that refusal as it comes back.
    await refused;
    await expect(strip(other).getByRole("button", { name: /^Put back/ })).toBeVisible();
    // The newer edit, the session's second, analysed in both windows before this one undoes it:
    // the second window's strip, open on it, asks it again under the revision that analysis
    // brings, and asked after the undo, it is refused as no longer on top.
    await expect(page.locator(".updating-status")).toHaveText(
      "Wrote 2 files for the limits of ValueA: controller.ddd.json, sensor_hub.ddd.json.",
      { timeout: CHANGE_ANALYSIS_WAIT_MS },
    );
    await expect
      .poll(analysedThere, { timeout: CHANGE_ANALYSIS_WAIT_MS })
      .toBeGreaterThanOrEqual(2);

    // This window undoes the newer edit: the first is back on top, and the second window offers it
    // whole - its preview and its Put back, nothing said of a refusal no longer true.
    await page.getByRole("button", { name: "Undo the limits of ValueA" }).click();
    await strip(page)
      .getByRole("button", { name: /^Put back/ })
      .click();
    await expect(other.getByRole("button", { name: "Undo the unit of ValueA" })).toBeVisible();
    await expect(strip(other).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
    await expect(strip(other).getByRole("button", { name: "Put back 1 file" })).toBeVisible();
    await expect(strip(other).getByRole("status")).toHaveCount(0);
    expect(await other.evaluate(() => (window as unknown as { untrue: boolean }).untrue)).toBe(
      false,
    );
  } finally {
    await other.close();
  }
});

test("a preview refused after the strip was closed leaves nothing standing beside the name", async ({
  page,
  gui,
}) => {
  await settledAndAnalysed(page, gui);
  const undo = page.getByRole("button", { name: "Undo the unit of ValueA" });
  // The strip opened and closed again while its preview is held: the reader chose before the
  // answer came.
  const release = await held(page, "/api/undo");
  try {
    await undo.click();
    await expect(strip(page).getByText("Reading the files…", { exact: true })).toBeVisible();
    await undo.click();
    await expect(strip(page)).toHaveCount(0);
  } catch (error) {
    release();
    throw error;
  }
  // Saved from outside meanwhile, so that the preview, let through now, is refused and the edit
  // taken off the stack.
  driftIn(gui.directory, CONTROLLER, "ValueA", "kPa");
  const refused = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/api/undo" && response.status() === 409,
  );
  release();
  await refused;
  // The control goes with the edit, and no word of it is left standing with the strip closed.
  await expect(undo).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Nothing left to undo" })).toHaveCount(0);
});

test("a preview refused for a file that cannot be read is read again from the strip, which then offers the edit", async ({
  page,
  gui,
}) => {
  await settledAndAnalysed(page, gui);
  // The server refuses the preview of a file it cannot read, and keeps the edit. The route
  // answers this one preview as it does, word for word: a mode does not stop a read on Windows,
  // and a journey runs there too. Every later request goes to the server, each preview counted.
  let asked = 0;
  await page.route(
    (url) => url.pathname === "/api/undo",
    async (route) => {
      if (route.request().method() !== "GET") {
        await route.fallback();
        return;
      }
      asked += 1;
      if (asked > 1) {
        await route.fallback();
        return;
      }
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({
          error: "stale",
          message: "controller.ddd.json can no longer be read",
        }),
      });
    },
  );
  await page.getByRole("button", { name: "Undo the unit of ValueA" }).click();
  await expect(strip(page).getByRole("status")).toHaveText(
    "controller.ddd.json can no longer be read. Nothing was put back; the page shows the files " +
      "as they are.",
  );
  await expect(strip(page).getByRole("button", { name: /^Put back/ })).toHaveCount(0);

  // A revision landing asks the server nothing while the strip holds the refusal: the files are
  // read again when the reader asks.
  await revisionLanded(page, gui);
  await expect(strip(page).getByRole("button", { name: "Read the files again" })).toBeVisible();
  expect(asked).toBe(1);

  // The file mended, the strip reads it again, never closed, and offers the edit whole. While the
  // files are read it says so, and offers no button to ask again.
  let release = (): void => undefined;
  const released = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    (url) => url.pathname === "/api/undo",
    async (route) => {
      if (route.request().method() === "GET") await released;
      await route.fallback();
    },
    { times: 1 },
  );
  const again = strip(page).getByRole("button", { name: "Read the files again" });
  try {
    await again.click();
    await expect(strip(page).getByText("Reading the files…", { exact: true })).toBeVisible();
    await expect(again).toHaveCount(0);
  } finally {
    release();
  }
  await expect(strip(page).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  await expect(strip(page).getByText("Reading the files…")).toHaveCount(0);
  await expect(strip(page).getByRole("status")).toHaveCount(0);
  await strip(page).getByRole("button", { name: "Put back 1 file" }).click();
  await expect.poll(() => unitOfValueA(gui)).toBe("rpm");
  expect(asked).toBe(2);
});

test("an edit whose Put back meets a file it cannot read is offered again until a revision lands, then read again", async ({
  page,
  gui,
}) => {
  await settledAndAnalysed(page, gui);
  // The server refuses the Put back of a file it cannot read, and keeps the edit, answered
  // here as it is, as the preview's refusal is above. Every preview is counted: the strip asks
  // none while it holds this refusal, which leaves it no answer kept to give an ask instead.
  let asked = 0;
  let refused = 0;
  await page.route(
    (url) => url.pathname === "/api/undo",
    async (route) => {
      const method = route.request().method();
      if (method === "GET") asked += 1;
      if (method !== "POST" || refused > 0) {
        await route.fallback();
        return;
      }
      refused += 1;
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({
          error: "stale",
          message: "controller.ddd.json can no longer be read",
        }),
      });
    },
  );
  await page.getByRole("button", { name: "Undo the unit of ValueA" }).click();
  await strip(page).getByRole("button", { name: "Put back 1 file" }).click();
  // Said beside the edit, offered again as the strip read it.
  await expect(strip(page).getByRole("status")).toHaveText(
    "controller.ddd.json can no longer be read. Nothing was put back; the page shows the files " +
      "as they are.",
  );
  await expect(strip(page).getByRole("button", { name: "Put back 1 file" })).toBeVisible();

  // A revision landing asks the server nothing: what the strip read is not that revision's, and
  // it offers to read the files again in its place.
  await revisionLanded(page, gui);
  await expect(strip(page).getByRole("button", { name: "Read the files again" })).toBeVisible();
  await expect(strip(page).getByRole("button", { name: /^Put back/ })).toHaveCount(0);
  expect(asked).toBe(1);

  // Read again, the edit is offered whole, and put back.
  await strip(page).getByRole("button", { name: "Read the files again" }).click();
  await expect(strip(page).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  await expect(strip(page).getByRole("status")).toHaveCount(0);
  await strip(page).getByRole("button", { name: "Put back 1 file" }).click();
  await expect.poll(() => unitOfValueA(gui)).toBe("rpm");
  expect(asked).toBe(2);
  expect(refused).toBe(1);
});

test("the control stands beside a component's name too", async ({ page, gui }) => {
  await changedAndAnalysed(gui, () => drift(gui.directory));
  await page.goto(gui.address);
  await expect(page.getByLabel("SensorHub to Controller: 2 variables, error")).toBeVisible();
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("button", { name: "Set the unit of ValueA" }).click();
  await page
    .getByRole("complementary", { name: "ValueA" })
    .getByRole("button", { name: "Apply to 1 file" })
    .click();
  await expect(page.getByRole("button", { name: "Undo the unit of ValueA" })).toBeVisible();

  // Back to the project and into another component, the way a reader walks there: nothing
  // about the control is one screen's own.
  await page.getByRole("button", { name: "DemoDevice" }).click();
  await page.getByRole("button", { name: "SensorHub", exact: true }).click();
  await expect(page.getByRole("button", { name: "Undo the unit of ValueA" })).toBeVisible();
});

/** ValueA's disagreement settled from Controller's panel, and the analysis of that edit landed.
 * The strip's preview is asked under the revision the page holds (`["undo", at, revision]`), so
 * one asked before that analysis lands is asked again when it does: a journey that holds or
 * fails the preview waits for the heading to stop saying the findings are updating first. */
async function settledAndAnalysed(page: Page, gui: Gui): Promise<void> {
  await changedAndAnalysed(gui, () => drift(gui.directory));
  await page.goto(gui.address);
  await expect(page.getByLabel("SensorHub to Controller: 2 variables, error")).toBeVisible();
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("button", { name: "Set the unit of ValueA" }).click();
  const panel = page.getByRole("complementary", { name: "ValueA" });
  await panel.getByRole("button", { name: "Apply to 1 file" }).click();
  await expect(panel.getByText("Nothing to change")).toBeVisible();
  // Analysed: the heading's status says what Apply wrote, and no longer that the findings are
  // updating.
  await expect(page.locator(".updating-status")).toHaveText(
    "Wrote 1 file for the unit of ValueA: controller.ddd.json.",
    { timeout: CHANGE_ANALYSIS_WAIT_MS },
  );
}

/** The last edit `page` has read an analysis of, as its own state answers say (`State.edits`, once
 * `analysing` is over): read as the journey goes. */
function analysedEdits(page: Page): () => number {
  let last = 0;
  page.on("response", (response) => {
    if (new URL(response.url()).pathname !== "/api/state") return;
    response
      .json()
      .then((body: { analysing: boolean; edits: number }) => {
        if (!body.analysing) last = Math.max(last, body.edits);
      })
      .catch(() => undefined);
  });
  return () => last;
}

/** Saves the project's description from outside, and waits until the page has drawn the revision
 * that reads it: the component's page asks for that revision's table in the drawing the strip
 * would ask its own preview in, and this waits on that request's answer. */
async function revisionLanded(page: Page, gui: Gui): Promise<void> {
  const asked = page.waitForRequest(
    (request) => new URL(request.url()).pathname === "/api/component",
    { timeout: CHANGE_ANALYSIS_WAIT_MS },
  );
  const description = join(gui.directory, "demo.ddd.json");
  writeFileSync(description, `${readFileSync(description, "utf8")}\n`);
  await (await asked).response();
}

/** The unit Controller's file states for ValueA. */
function unitOfValueA(gui: Gui): string | undefined {
  const text = readFileSync(join(gui.directory, CONTROLLER), "utf8");
  return /"name": "ValueA"[\s\S]*?"unit": "([^"]*)"/.exec(text)?.[1];
}

test("the strip says it is reading the files an undo would put back, until it has", async ({
  page,
  gui,
}) => {
  await settledAndAnalysed(page, gui);
  const release = await held(page, "/api/undo");
  try {
    await page.getByRole("button", { name: "Undo the unit of ValueA" }).click();
    await expect(strip(page).getByText("Reading the files…", { exact: true })).toBeVisible();
    await expect(strip(page).getByRole("button", { name: "Put back 1 file" })).toHaveCount(0);
  } finally {
    release();
  }
  await expect(strip(page).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  await expect(strip(page).getByRole("button", { name: "Put back 1 file" })).toBeVisible();
  await expect(strip(page).getByText("Reading the files…", { exact: true })).toHaveCount(0);
});

test("an undo the server fails on is refused in the strip in its words, and offered again there, each press sent once", async ({
  page,
  gui,
}) => {
  await settledAndAnalysed(page, gui);
  const undo = page.getByRole("button", { name: "Undo the unit of ValueA" });
  await undo.click();
  await expect(strip(page).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  const putBack = strip(page).getByRole("button", { name: "Put back 1 file" });
  // Only now, with the preview read: the one request it meets is the press's `POST`. The preview
  // is asked again at a new revision only, and none is coming.
  const failed = await failing(page, "/api/undo", "http", 1);
  await putBack.click();
  // The refusal is said, and the entry, still on the stack, is offered again under it, whole: the
  // reader presses again with no need to close the strip.
  await expect(strip(page).getByRole("status")).toHaveText(
    `The undo was refused: ${SERVER_FAILED}`,
  );
  await expect(strip(page).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  await expect(putBack).toBeEnabled();
  // A guard against a write by another path: the POST is answered by `failing`, not the server.
  expect(unitOfValueA(gui)).toBe("%");
  // A `POST` is never sent again of itself (`sentAgain`, client.ts): a press sends each one.
  expect(failed()).toBe(1);
  await putBack.click();
  await expect.poll(() => unitOfValueA(gui)).toBe("rpm");
  await expect(undo).toHaveCount(0);
  expect(failed()).toBe(1);
});

test("an undo refused because a file is read-only is offered again in the strip, and goes through once the file is writable", async ({
  page,
  gui,
}) => {
  await settledAndAnalysed(page, gui);
  const controller = join(gui.directory, CONTROLLER);
  await page.getByRole("button", { name: "Undo the unit of ValueA" }).click();
  const putBack = strip(page).getByRole("button", { name: "Put back 1 file" });
  await expect(putBack).toBeVisible();
  chmodSync(controller, 0o444);
  try {
    await putBack.click();
    await expect(strip(page).getByRole("status")).toHaveText(
      /^The undo was refused: .*controller\.ddd\.json is read-only, so nothing was put back$/,
    );
    // Nothing was written, and the edit stays on the stack, offered again under the sentence.
    expect(unitOfValueA(gui)).toBe("%");
    await expect(strip(page).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
    await expect(putBack).toBeEnabled();
  } finally {
    chmodSync(controller, 0o644);
  }
  // The file made writable again, the same press goes through, the strip never closed between.
  await putBack.click();
  await expect.poll(() => unitOfValueA(gui)).toBe("rpm");
  await expect(strip(page)).toHaveCount(0);
});

test("an undo refused keeps its sentence for its own entry, and an edit made with the strip open is offered to undo", async ({
  page,
  gui,
}) => {
  await settledAndAnalysed(page, gui);
  await page.getByRole("button", { name: "Undo the unit of ValueA" }).click();
  await expect(strip(page).getByText("Puts back 1 file: controller.ddd.json")).toBeVisible();
  // The press's `POST` alone fails: the preview the next entry asks for goes through.
  await failing(page, "/api/undo", "http", 1);
  await strip(page).getByRole("button", { name: "Put back 1 file" }).click();
  const refused = strip(page).getByRole("status");
  await expect(refused).toHaveText(`The undo was refused: ${SERVER_FAILED}`);

  // Another edit, from the panel still open, while the strip stays open: the top of the stack is
  // that edit now, and the refusal was of the one before it. The strip offers the new entry - its
  // preview and its Put back - and no longer says what was refused of the old one.
  const panel = page.getByRole("complementary", { name: "ValueA" });
  await panel.getByRole("row", { name: /^limits/ }).click();
  await panel.getByLabel("Max").fill("50");
  await panel.getByRole("button", { name: /^Apply to/ }).click();
  await expect(page.getByRole("button", { name: "Undo the limits of ValueA" })).toBeVisible();
  await expect(strip(page).getByRole("button", { name: /^Put back/ })).toBeVisible();
  await expect(refused).toHaveCount(0);
});

test("a preview the server fails on is said to have failed in the strip, before any undo was asked", async ({
  page,
  gui,
}) => {
  await settledAndAnalysed(page, gui);
  // Registered before the strip is opened, whose first ask is the preview's `GET`: failed, it
  // leaves no "Put back" to press, so no `POST` follows. Nothing was refused, and no undo asked:
  // the strip says that reading the files failed.
  const failed = await failing(page, "/api/undo", "http");
  await page.getByRole("button", { name: "Undo the unit of ValueA" }).click();
  await expect(strip(page).getByRole("status")).toHaveText(
    `Reading the files failed: ${SERVER_FAILED}.`,
  );
  await expect(strip(page).getByRole("button", { name: /^Put back/ })).toHaveCount(0);
  expect(unitOfValueA(gui)).toBe("%");
  expect(failed()).toBe(1);
});

test("an Undo button of a long label appearing moves neither Add a declaration nor the table", async ({
  page,
  copiedGui,
}) => {
  // A variable of 86 characters: the label of its unit's undo is 100 characters long.
  const variable = "V".repeat(86);
  const gui = await copiedGui("demo", (directory) => renameValueA(directory, variable));
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  const add = page.getByRole("button", { name: "Add a declaration" });
  const table = page.getByRole("grid").first();
  await expect(add).toBeVisible();
  const [addBefore, tableBefore] = [await add.boundingBox(), await table.boundingBox()];
  await page.getByRole("button", { name: `Set the unit of ${variable}` }).click();
  const panel = page.getByRole("complementary", { name: variable });
  const picker = panel.getByRole("combobox", { name: `Unit of ${variable}` });
  await typedIntoChooser(picker, "rpm");
  await page.getByRole("option", { name: "rpm", exact: true }).first().click();
  await panel.getByRole("button", { name: /^Apply to/ }).click();
  const undo = page.getByRole("button", { name: /^Undo / });
  await expect(undo).toBeVisible();
  await panel.getByRole("button", { name: /^Close/ }).click();
  expect((await add.boundingBox())?.y).toBe(addBefore?.y);
  expect((await table.boundingBox())?.y).toBe(tableBefore?.y);
});

test("an Undo button of a long label is drawn on one line, cut short, in a window 375 wide", async ({
  page,
  copiedGui,
}) => {
  // A variable of 86 characters: its unit's undo reads "Undo the unit of" and the name.
  const variable = "V".repeat(86);
  const gui = await copiedGui("demo", (directory) => renameValueA(directory, variable));
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("button", { name: `Set the unit of ${variable}` }).click();
  const panel = page.getByRole("complementary", { name: variable });
  const picker = panel.getByRole("combobox", { name: `Unit of ${variable}` });
  await typedIntoChooser(picker, "rpm");
  await page.getByRole("option", { name: "rpm", exact: true }).first().click();
  await panel.getByRole("button", { name: /^Apply to/ }).click();
  const undo = page.getByRole("button", { name: /^Undo / });
  await expect(undo).toBeVisible();
  await page.setViewportSize({ width: 375, height: 800 });

  const label = undo.locator(".undo-label");
  // The whole label is the button's tooltip, and what is drawn of it is cut with an ellipsis: one
  // line of the label's own font, cut where its box ends.
  await expect(label).toHaveAttribute("title", `Undo the unit of ${variable}`);
  const drawn = await label.evaluate((element) => {
    const style = getComputedStyle(element);
    return {
      height: element.getBoundingClientRect().height,
      font: Number.parseFloat(style.fontSize),
      cut: element.scrollWidth > element.clientWidth,
      ellipsis: style.textOverflow,
      hides: style.overflowX,
    };
  });
  expect(drawn.height).toBeLessThan(drawn.font * 2);
  expect(drawn.cut).toBe(true);
  expect(drawn.ellipsis).toBe("ellipsis");
  // A browser draws the ellipsis only where the box hides what overflows it: left visible, the
  // label would run on past its button with none.
  expect(drawn.hides).not.toBe("visible");
  // And the button stays inside the window.
  const box = await undo.boundingBox();
  if (box === null) throw new Error("the Undo button draws no box");
  expect(box.x + box.width).toBeLessThanOrEqual(375);
});

/**
 * The Undo control joins a heading's row after the controls in it, just before the row's status, as
 * the project's own heading has it: drawn before Add a declaration and the way back to the tab the
 * page was reached from, it would move both by its width as an Apply's edit reaches the state, and
 * a press made on either would then open the strip.
 */
test("Add a declaration and the way back keep their place in a component's heading as the Undo control joins it", async ({
  page,
  gui,
}) => {
  const panel = await openPanel(page, gui.address, "ValueA");
  const add = page.getByRole("button", { name: "Add a declaration" });
  const back = page.getByRole("button", { name: "Back to Graph", exact: true });
  await expect(panel.getByRole("combobox", { name: "Unit of ValueA" })).toBeVisible();
  await expect(back).toBeVisible();
  const before = [await placed(add), await placed(back)];
  await chooseUnit(page, "rpm");
  await panel.getByRole("button", { name: "Apply to 2 files" }).click();
  await expect(page.getByRole("button", { name: "Undo the unit of ValueA" })).toBeVisible();
  expect([await placed(add), await placed(back)]).toEqual(before);
});
