import type { Page } from "@playwright/test";
import { held, tabledByTheServer } from "./demo";
import { expect, test } from "./fixtures";

/** Controller's page with its table filtered to the declarations whose name holds `text`, so that
 * the rows asked of sit in the drawn window whatever the viewport. */
async function filtered(page: Page, address: string, text: string): Promise<void> {
  await page.goto(address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  await page.getByRole("textbox", { name: "Filter declarations" }).fill(text);
}

test("the Unit cell of a declaration naming a type reads the unit that type fixes", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", tabledByTheServer);
  await filtered(page, gui.address, "Gain");
  // Neither declaration states a unit of its own: `Gain_t` fixes hertz for both.
  await expect(page.getByRole("button", { name: "Set the unit of GainA" })).toHaveText("Hz");
  await expect(page.getByRole("button", { name: "Set the unit of GainRow" })).toHaveText("Hz");
});

test("a curve naming a structure shows its shape as plain text, with no button to a grid", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", tabledByTheServer);
  await filtered(page, gui.address, "PairCurve");
  const row = page.getByRole("row", { name: /PairCurve/ });
  // The Kind cell says curve too: the Shape cell is the fourth gridcell, the name being the row header.
  const shape = row.getByRole("gridcell").nth(3);
  await expect(shape).toHaveText("curve");
  await expect(shape.getByRole("button")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Show the values of PairCurve" })).toHaveCount(0);
});

test("a number of no dimensions initialised with text opens its values page, which shows the text", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", tabledByTheServer);
  await filtered(page, gui.address, "TextScalar");
  const open = page.getByRole("button", { name: "Show the values of TextScalar" });
  await expect(open).toHaveText("scalar");
  await open.click();
  await expect(
    page.getByRole("heading", { name: "TextScalar", level: 1, exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("'TextScalar' is initialised with text, not with a grid", { exact: true }),
  ).toBeVisible();
});

test("a declaration of no shape initialised with a list opens a page that says it has no cell", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", tabledByTheServer);
  await filtered(page, gui.address, "ListScalar");
  const open = page.getByRole("button", { name: "Show the values of ListScalar" });
  await expect(open).toHaveText("scalar");
  await open.click();
  await expect(page.getByText("'ListScalar' has no cell for a value to sit in")).toBeVisible();
});

test("a declaration naming a type shows its button without the project's types being read", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", tabledByTheServer);
  const release = await held(page, "/api/types", { every: true });
  try {
    await filtered(page, gui.address, "GainRow");
    await expect(page.getByRole("button", { name: "Show the values of GainRow" })).toHaveText("3");
  } finally {
    release();
  }
});
