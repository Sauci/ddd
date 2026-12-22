import type { Locator, Page } from "@playwright/test";
import {
  CONTROLLER,
  drift,
  driftDatatypeIn,
  dump,
  openPanel,
  SENSOR_HUB,
  typedIntoChooser,
  unstamp,
} from "./demo";
import { CHANGE_ANALYSIS_WAIT_MS, changedAndAnalysed, expect, test } from "./fixtures";

// What the page draws for keyboard use and a readable canvas (16:I11, 16:I12, 16:M14, 16:M19,
// decision 16.3): the arrows' and the focus ring's contrast, measured from computed styles, the
// selected row's mark, forced colours included, a severity told in a word as well as a colour, and
// the reduced-motion preference. No WCAG level is claimed; 3:1 is what a graphic that carries
// meaning is held to, and what each is measured against here.

/** The contrast the page's graphics keep with their ground (WCAG 1.4.11's 3:1). */
const GRAPHIC = 3;

/** The contrast ratio of two `rgb()` or `rgba()` strings read off computed styles, WCAG's own
 * formula. A foreground with an alpha is laid over the ground first, as it is painted: a ring at a
 * tenth of its colour is measured as the pale mark it is. Any other string is thrown at, named: a
 * `color(srgb ...)` has channels from 0 to 1, and `none`, which a path with no stroke computes,
 * is no colour at all, so reading either as `rgb()` would measure a black. A ground with an alpha
 * is refused as well: `drawnBy` lays every background over the one beneath it. */
function contrast(foreground: string, ground: string): number {
  const numbers = (colour: string) => {
    if (!/^rgba?\(/.test(colour)) throw new Error(`contrast reads rgb() and rgba(), not ${colour}`);
    return (colour.match(/[\d.]+/g) ?? []).map(Number);
  };
  const [gr = 0, gg = 0, gb = 0, groundAlpha = 1] = numbers(ground);
  if (groundAlpha !== 1) throw new Error(`contrast reads a ground with no alpha, not ${ground}`);
  const [fr = 0, fg = 0, fb = 0, alpha = 1] = numbers(foreground);
  const over = (top: number, below: number) => alpha * top + (1 - alpha) * below;
  const luminance = (rgb: number[]) => {
    const linear = (channel: number) => {
      const value = channel / 255;
      return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
    };
    const [r = 0, g = 0, b = 0] = rgb;
    return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
  };
  const [light, dark] = [
    luminance([over(fr, gr), over(fg, gg), over(fb, gb)]),
    luminance([gr, gg, gb]),
  ].sort((a, b) => b - a);
  return ((light ?? 0) + 0.05) / ((dark ?? 0) + 0.05);
}

/** What every element a selector matches draws its stroke and its outline in, and what is behind
 * it, read from computed styles. An outline lies outside its element where its offset is 0 or
 * more, and what is behind it is then what is around the element, which may paint a background of
 * its own: the ground starts at the element's parent. Below 0 it lies over the element, and the
 * ground starts at the element. The ground is each background up the ancestors laid over the one
 * beneath it, up to the first opaque one or the page's white. The stroke and the outline are
 * drawn at the product of the opacities of the elements from the element itself up to, and not
 * including, the one whose background is the nearest of the ground, and a ground is refused where
 * that element, or any element above it, is drawn at an opacity below 1: it fades with what is
 * drawn over it, whatever element the fading is on. A stroke or an outline in a colour that is
 * not `rgb()` or `rgba()` is left as it is, for `contrast` to refuse; a background in one, met on
 * the walk, is refused here with the selector and the colour named, as it cannot be laid over the
 * one beneath it. */
function drawnBy(page: Page, selector: string) {
  return page.locator(selector).evaluateAll((nodes, selector) => {
    const channels = (colour: string) =>
      /^rgba?\(/.test(colour) ? (colour.match(/[\d.]+/g) ?? []).map(Number) : null;
    const faded = (colour: string, opacity: number) => {
      const [r, g, b, alpha = 1] = channels(colour) ?? [];
      if (opacity === 1 || r === undefined) return colour;
      return `rgba(${r}, ${g}, ${b}, ${alpha * opacity})`;
    };
    return nodes.map((node) => {
      const style = getComputedStyle(node);
      const offset = Number.parseFloat(style.outlineOffset);
      const outside = offset >= 0;
      const layers: number[][] = [];
      let opacity = 1;
      let behind: Element | null = null;
      for (
        let at: Element | null = outside ? node.parentElement : node;
        at !== null;
        at = at.parentElement
      ) {
        const colour = getComputedStyle(at).backgroundColor;
        const layer = channels(colour);
        if (layer === null) throw new Error(`${selector} stands on ${colour}, which is not read`);
        if ((layer[3] ?? 1) === 0) continue;
        behind ??= at;
        layers.push(layer);
        if ((layer[3] ?? 1) === 1) break;
      }
      for (let at: Element | null = node; at !== null && at !== behind; at = at.parentElement) {
        opacity *= Number.parseFloat(getComputedStyle(at).opacity);
      }
      for (let at: Element | null = behind; at !== null; at = at.parentElement) {
        if (Number.parseFloat(getComputedStyle(at).opacity) < 1) {
          throw new Error(`${selector} stands on a ground drawn at an opacity below 1`);
        }
      }
      let ground = [255, 255, 255];
      for (const [r = 0, g = 0, b = 0, alpha = 1] of layers.reverse()) {
        const [gr = 0, gg = 0, gb = 0] = ground;
        ground = [
          alpha * r + (1 - alpha) * gr,
          alpha * g + (1 - alpha) * gg,
          alpha * b + (1 - alpha) * gb,
        ];
      }
      return {
        stroke: faded(style.stroke, opacity),
        outlineStyle: style.outlineStyle,
        outlineWidth: Number.parseFloat(style.outlineWidth),
        outlineOffset: offset,
        outlineColour: faded(style.outlineColor, opacity),
        ground: `rgb(${ground.join(", ")})`,
      };
    });
  }, selector);
}

/** The one ring a selector matches, outline style, width and colour with its ground. A ring with
 * part of it over its element and part beyond it, its offset between minus its width and 0, has
 * no one ground, and is refused. */
async function ringOf(page: Page, selector: string) {
  const [ring, ...others] = await drawnBy(page, selector);
  expect(others).toHaveLength(0);
  if (ring === undefined) throw new Error(`${selector} matches nothing`);
  if (ring.outlineOffset < 0 && ring.outlineOffset > -ring.outlineWidth) {
    throw new Error(`${selector} draws a ring across its element's edge`);
  }
  return ring;
}

/** What the four edges of `row`'s box paint, read off the screen's own pixels rather than computed
 * styles, which report a mark whether or not anything covers it: for the top, bottom, left and
 * right edge, two pixels deep, the share of its pixels standing at 3:1 or more from the ground - the
 * colour most of the row's inside is painted in. A mark drawn around the row paints all four
 * whole; a row with none paints its top edge in its ground. The box is read where the browser
 * paints it, its edges rounded to whole pixels: a row standing at 245.5px is painted from 246. */
async function edgesPainted(page: Page, row: Locator): Promise<number[]> {
  await row.scrollIntoViewIfNeeded();
  const box = await row.boundingBox();
  if (box === null) throw new Error("the row is not drawn");
  const [left, top] = [Math.round(box.x), Math.round(box.y)];
  const clip = {
    x: left,
    y: top,
    width: Math.round(box.x + box.width) - left,
    height: Math.round(box.y + box.height) - top,
  };
  const shot = (await page.screenshot({ clip })).toString("base64");
  return page.evaluate(async (png) => {
    const image = new Image();
    image.src = `data:image/png;base64,${png}`;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.width;
    canvas.height = image.height;
    const drawing = canvas.getContext("2d");
    if (drawing === null) throw new Error("no canvas to read the pixels on");
    drawing.drawImage(image, 0, 0);
    const { data, width, height } = drawing.getImageData(0, 0, image.width, image.height);
    const at = (x: number, y: number) => {
      const from = (y * width + x) * 4;
      return [...data.slice(from, from + 3)];
    };
    const counts = new Map<string, number>();
    for (let y = 4; y < height - 4; y += 1) {
      for (let x = 4; x < width - 4; x += 1) {
        const colour = at(x, y).join(",");
        counts.set(colour, (counts.get(colour) ?? 0) + 1);
      }
    }
    const [ground] = [...counts.entries()].sort((one, other) => other[1] - one[1])[0] ?? [""];
    const luminance = (rgb: number[]) => {
      const linear = (channel: number) => {
        const value = channel / 255;
        return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
      };
      const [r = 0, g = 0, b = 0] = rgb.map(linear);
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    const behind = luminance(ground.split(",").map(Number));
    const apart = (rgb: number[]) => {
      const [light, dark] = [luminance(rgb), behind].sort((one, other) => other - one);
      return ((light ?? 0) + 0.05) / ((dark ?? 0) + 0.05) >= 3;
    };
    const share = (pixels: number[][]) => pixels.filter(apart).length / pixels.length;
    const band = (xs: number[], ys: number[]) => xs.flatMap((x) => ys.map((y) => at(x, y)));
    const across = Array.from({ length: width }, (_, x) => x);
    const down = Array.from({ length: height }, (_, y) => y);
    return [
      share(band(across, [0, 1])),
      share(band(across, [height - 2, height - 1])),
      share(band([0, 1], down)),
      share(band([width - 2, width - 1], down)),
    ];
  }, shot);
}

/** What a long table's selected row, `selected`, and a row it does not select, `other`, paint at
 * their edges (`edgesPainted`): the selected row's four, and the other's top. */
async function marksOf(page: Page, selected: Locator, other: Locator) {
  await expect(selected).toHaveAttribute("aria-selected", "true");
  // Away from the rows, so that the pointer stands on none of them.
  await page.mouse.move(0, 0);
  const [top, bottom, left, right] = await edgesPainted(page, selected);
  const [above] = await edgesPainted(page, other);
  return { selected: { top, bottom, left, right }, other: above };
}

/** A selected row marked all around, and the row beside it not at all (`marksOf`). */
const MARKED = {
  selected: {
    top: expect.closeTo(1, 1),
    bottom: expect.closeTo(1, 1),
    left: expect.closeTo(1, 1),
    right: expect.closeTo(1, 1),
  },
  other: expect.closeTo(0, 1),
};

/** How far the focused element's outline reaches past the box that clips it, in px: the outline's
 * own box (the element's, grown by its offset and width) against the padding box of every ancestor
 * that clips (an `overflow` other than visible). Zero or less is a ring drawn whole. */
function clippedBy(page: Page): Promise<{ ring: number; clip: number; by: string }> {
  return page.evaluate(() => {
    const node = document.activeElement;
    if (node === null) throw new Error("nothing is focused");
    const style = getComputedStyle(node);
    if (style.outlineStyle === "none") throw new Error("the focused element draws no outline");
    const grown = Number.parseFloat(style.outlineWidth) + Number.parseFloat(style.outlineOffset);
    const box = node.getBoundingClientRect();
    let worst = { ring: grown, clip: Number.NEGATIVE_INFINITY, by: "" };
    for (let at = node.parentElement; at !== null; at = at.parentElement) {
      const around = getComputedStyle(at);
      if (around.overflowX === "visible" && around.overflowY === "visible") continue;
      const edge = at.getBoundingClientRect();
      const inside = {
        left: edge.left + at.clientLeft,
        top: edge.top + at.clientTop,
        right: edge.left + at.clientLeft + at.clientWidth,
        bottom: edge.top + at.clientTop + at.clientHeight,
      };
      const past = Math.max(
        inside.left - (box.left - grown),
        inside.top - (box.top - grown),
        box.right + grown - inside.right,
        box.bottom + grown - inside.bottom,
      );
      if (past > worst.clip)
        worst = { ring: grown, clip: past, by: `${at.tagName}.${at.className}` };
    }
    return worst;
  });
}

for (const forced of [false, true]) {
  const mode = forced ? "forced colours" : "normal colours";

  test(`every arrow of a clean graph keeps 3:1 with the canvas, in ${mode}`, async ({
    page,
    gui,
  }) => {
    await page.emulateMedia({ forcedColors: forced ? "active" : "none" });
    await page.goto(gui.address);
    await expect(page.locator(".react-flow__edge-path").first()).toBeVisible();
    const arrows = await drawnBy(page, ".react-flow__edge-path");
    expect(arrows).toHaveLength(7);
    for (const arrow of arrows) {
      expect(contrast(arrow.stroke, arrow.ground)).toBeGreaterThanOrEqual(GRAPHIC);
    }
    // The heads, drawn by React Flow's marker, are as dark as the strokes they end. A head is read
    // under the marker that holds it, which no opacity of an arrow reaches, though the browser
    // draws the head at it: an arrow drawn faded is caught by its stroke, above.
    const heads = await drawnBy(page, ".react-flow__arrowhead polyline");
    expect(heads.length).toBeGreaterThan(0);
    for (const head of heads) {
      expect(contrast(head.stroke, head.ground)).toBeGreaterThanOrEqual(GRAPHIC);
    }
  });

  test(`a button reached by Tab shows an outline of 3:1, in ${mode}`, async ({ page, gui }) => {
    await page.emulateMedia({ forcedColors: forced ? "active" : "none" });
    await page.goto(gui.address);
    await expect(page.getByRole("link", { name: "Graph" })).toBeVisible();
    for (let tabs = 0; tabs < 12; tabs += 1) {
      await page.keyboard.press("Tab");
      if (await page.evaluate(() => document.activeElement?.classList.contains("button"))) break;
    }
    const ring = await ringOf(page, ".button:focus-visible");
    expect(ring.outlineStyle).not.toBe("none");
    expect(ring.outlineWidth).toBeGreaterThanOrEqual(2);
    expect(contrast(ring.outlineColour, ring.ground)).toBeGreaterThanOrEqual(GRAPHIC);
  });

  test(`a chooser's field reached by Tab shows an outline of 3:1, and so does its ▾ where a reader's tool focuses it, in ${mode}`, async ({
    page,
    gui,
  }) => {
    await page.emulateMedia({ forcedColors: forced ? "active" : "none" });
    await page.goto(gui.address);
    // The masthead's go-to, the one chooser of every page.
    const field = page.getByRole("combobox", { name: "Go to a variable" });
    // Enabled once the project's first analysis has landed: Tab passes over it until then.
    await expect(field).toBeEnabled();
    for (let tabs = 0; tabs < 12; tabs += 1) {
      await page.keyboard.press("Tab");
      if (await field.evaluate((node) => node === document.activeElement)) break;
    }
    await expect(field).toBeFocused();
    const ring = await ringOf(page, ".combo[data-focused] .combo-field");
    expect(ring.outlineStyle).not.toBe("none");
    expect(ring.outlineWidth).toBeGreaterThanOrEqual(2);
    expect(contrast(ring.outlineColour, ring.ground)).toBeGreaterThanOrEqual(GRAPHIC);

    // Its ▾ is no stop of Tab's (React Aria keeps it out of the order, and a press leaves the
    // focus in the field), but a screen reader may put the focus on it.
    const show = page.getByRole("button", { name: "Show the choices for Go to a variable" });
    await page.keyboard.press("Tab");
    await expect(show).not.toBeFocused();
    await page.keyboard.press("Shift");
    await show.focus();
    await expect(show).toBeFocused();
    const own = await ringOf(page, ".combo-field .react-aria-Button:focus-visible");
    expect(own.outlineStyle).not.toBe("none");
    expect(own.outlineWidth).toBeGreaterThanOrEqual(2);
    expect(contrast(own.outlineColour, own.ground)).toBeGreaterThanOrEqual(GRAPHIC);
  });

  test(`the choice the arrow keys are on in a chooser's list carries an outline of 3:1, in ${mode}`, async ({
    page,
    gui,
  }) => {
    await page.emulateMedia({ forcedColors: forced ? "active" : "none" });
    await page.goto(gui.address);
    const field = page.getByRole("combobox", { name: "Go to a variable" });
    await typedIntoChooser(field, "Value");
    await expect(page.getByRole("listbox")).toBeVisible();
    await field.press("ArrowDown");
    // The list never takes the focus: the field keeps it, and names the choice the keys are on.
    await expect(field).toBeFocused();
    await expect(field).toHaveAttribute("aria-activedescendant", /.+/);
    const ring = await ringOf(page, ".combo-choice[data-focus-visible]");
    expect(ring.outlineStyle).not.toBe("none");
    expect(ring.outlineWidth).toBeGreaterThanOrEqual(2);
    expect(contrast(ring.outlineColour, ring.ground)).toBeGreaterThanOrEqual(GRAPHIC);
  });

  test(`the selected row of a table carries an outline of its own, in ${mode}`, async ({
    page,
    gui,
  }) => {
    drift(gui.directory);
    await page.emulateMedia({ forcedColors: forced ? "active" : "none" });
    await page.goto(gui.address);
    await page.getByRole("link", { name: "Findings" }).click();
    const rows = page.getByRole("row", { name: "definition-mismatch" });
    await rows.first().click({ timeout: CHANGE_ANALYSIS_WAIT_MS });
    await expect(page.getByRole("complementary", { name: "definition-mismatch" })).toBeVisible();
    const ring = await ringOf(page, ".react-aria-Row[data-selected]");
    expect(ring.outlineStyle).not.toBe("none");
    expect(ring.outlineWidth).toBeGreaterThanOrEqual(2);
    expect(contrast(ring.outlineColour, ring.ground)).toBeGreaterThanOrEqual(GRAPHIC);
    // And only the selected one: the other row of the pair draws none.
    await expect(await rows.nth(1).evaluate((node) => getComputedStyle(node).outlineStyle)).toBe(
      "none",
    );
  });

  test(`the selected row of a long table is marked all around in the pixels it paints, in ${mode}`, async ({
    page,
    gui,
  }) => {
    await changedAndAnalysed(gui, () => drift(gui.directory));
    await page.emulateMedia({ forcedColors: forced ? "active" : "none" });
    await page.goto(gui.address);
    // A component's declarations, and the keys of the variable a row of them opened.
    await page.getByRole("button", { name: "Controller", exact: true }).click();
    const declarations = page.getByRole("grid", { name: "Declarations of Controller" });
    await declarations.getByRole("row", { name: /ValueB/ }).click();
    // The unit cell of the row now selected, pressed through the row's mark: its key in the panel.
    await declarations.getByRole("button", { name: "Set the unit of ValueB" }).click();
    const keys = page
      .getByRole("complementary", { name: "ValueB" })
      .getByRole("grid", { name: "Keys of ValueB" });
    const marks = {
      declarations: await marksOf(
        page,
        declarations.getByRole("row", { name: /ValueB/ }),
        declarations.getByRole("row", { name: /ValueE/ }),
      ),
      keys: await marksOf(
        page,
        keys.getByRole("row", { name: /unit/ }),
        keys.getByRole("row", { name: /^kind/ }),
      ),
    };

    // Compare's table of findings, the project against itself: its drift filed on both files.
    await page.goto(gui.address);
    await page.getByRole("link", { name: "Compare" }).click();
    await page.getByRole("textbox", { name: "Baseline" }).fill("demo.ddd.json");
    await page.getByRole("button", { name: "Compare", exact: true }).click();
    const rows = page
      .getByRole("grid", { name: "Findings" })
      .getByRole("row", { name: /definition-mismatch/ });
    await expect(rows).toHaveCount(2);
    await rows.first().click();
    await expect(page.getByRole("complementary", { name: "definition-mismatch" })).toBeVisible();
    const compare = await marksOf(page, rows.first(), rows.nth(1));
    expect({ ...marks, compare }).toEqual({ declarations: MARKED, keys: MARKED, compare: MARKED });
  });

  test(`a link-styled button focused after a key was pressed keeps its outline whole, in ${mode}`, async ({
    page,
    gui,
  }) => {
    drift(gui.directory);
    await page.emulateMedia({ forcedColors: forced ? "active" : "none" });
    await page.goto(gui.address);
    // Controller's name in the Table's own cell, a link-styled button in a clipping cell.
    await page.getByRole("link", { name: "Table" }).click();
    const component = page.getByRole("button", { name: "Controller", exact: true });
    await page.keyboard.press("Shift");
    await component.focus();
    await expect(component).toBeFocused();
    expect((await clippedBy(page)).clip).toBeLessThanOrEqual(0);
    // The measure can see a cut: the same ring pushed 30 px out is past the cell's edge.
    await component.evaluate((node) => {
      node.style.outlineOffset = "30px";
    });
    expect((await clippedBy(page)).clip).toBeGreaterThan(0);
    await component.evaluate((node) => {
      node.style.outlineOffset = "";
    });

    // The unit of a declaration in a component's table, and the finding panel's Open link.
    await component.click();
    const unit = page.getByRole("button", { name: "Set the unit of ValueA" });
    await page.keyboard.press("Shift");
    await unit.focus();
    await expect(unit).toBeFocused();
    expect((await clippedBy(page)).clip).toBeLessThanOrEqual(0);

    await page.goto(gui.address);
    await page.getByRole("link", { name: "Findings" }).click();
    await page
      .getByRole("row", { name: /definition-mismatch/ })
      .first()
      .click({ timeout: CHANGE_ANALYSIS_WAIT_MS });
    const open = page.getByRole("complementary").getByRole("link", { name: /^Open / });
    await page.keyboard.press("Shift");
    await open.focus();
    await expect(open).toBeFocused();
    // The link's ring is held to what the button's is above: drawn, 2px wide or more, and at 3:1
    // from its ground, which is what is around the link, the ring standing outside it and the link
    // being painted in the ring's own colour. Nothing around the link may cut it either, as in the
    // two steps above.
    const ring = await ringOf(page, ".button:focus-visible");
    expect(ring.outlineStyle).not.toBe("none");
    expect(ring.outlineWidth).toBeGreaterThanOrEqual(2);
    expect(contrast(ring.outlineColour, ring.ground)).toBeGreaterThanOrEqual(GRAPHIC);
    expect((await clippedBy(page)).clip).toBeLessThanOrEqual(0);
  });
}

test("an info is toned as the Findings tab tones it, and said in a word, wherever it is shown", async ({
  page,
  gui,
}) => {
  // ValueH with no id reports `missing-id`, an info: neutral on the tab, so neutral on the
  // component's page and in its panel, never a warning's amber, with the word beside it.
  unstamp(gui.directory, CONTROLLER, "ValueH");
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Findings" }).click();
  const row = page.getByRole("row", { name: /missing-id/ });
  await expect(row.locator(".chip")).toHaveClass(/neutral/, { timeout: CHANGE_ANALYSIS_WAIT_MS });
  await expect(row).toHaveAccessibleName(/missing-id info/);

  const panel = await openPanel(page, gui.address, "ValueH");
  const finding = panel.getByRole("listitem").filter({ hasText: "missing-id" });
  await expect(finding.locator(".chip")).toHaveClass(/neutral/);
  await expect(finding).toContainText("missing-id info");
  const cell = page.getByRole("row", { name: /ValueH/ }).locator(".chip");
  await expect(cell).toHaveClass(/neutral/);
  await expect(page.getByRole("row", { name: /ValueH/ })).toContainText("missing-id info");
});

test("a cell of several findings reads as words, each severity apart from the next chip", async ({
  page,
  gui,
}) => {
  // ValueE without its id and drifted: Controller's row for it holds several findings, `missing-id`
  // among them, side by side, which read "missing-id infodefinition-mismatch error"
  // where the word ran into the next chip.
  unstamp(gui.directory, CONTROLLER, "ValueE");
  drift(gui.directory, "ValueE", "kHz");
  await page.goto(gui.address);
  await page.getByRole("button", { name: "Controller", exact: true }).click();
  const cell = page
    .getByRole("row", { name: /ValueE/ })
    .getByRole("gridcell")
    .filter({ hasText: "missing-id" });
  await expect
    .poll(() => cell.locator(".chip").count(), { timeout: CHANGE_ANALYSIS_WAIT_MS })
    .toBeGreaterThanOrEqual(2);
  // Each chip's check, a space, its severity word, then a space and the next: words, however many.
  const words = /^\S+ (?:info|warning|error)(?: \S+ (?:info|warning|error))+$/;
  await expect(cell).toHaveAccessibleName(words);
  // And in the text a reader copies.
  expect((await cell.innerText()).trim()).toMatch(words);
});

test("an error and a warning are said in their words beside their chips", async ({ page, gui }) => {
  drift(gui.directory);
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Findings" }).click();
  await expect(page.getByRole("row", { name: /definition-mismatch/ }).first()).toHaveAccessibleName(
    /definition-mismatch error/,
    { timeout: CHANGE_ANALYSIS_WAIT_MS },
  );
});

/** The widest finding a table's Check column is asked to hold: the longest name among the checks
 * the server knows - ddd's own, then the open project's plugins' - filed under the longest word a
 * severity is said in that it can carry, any of the three where a project may change its severity.
 * Asked of the server as `analysed` (fixtures.ts) asks it, so that a check added with a longer name
 * is the one measured. */
async function widestFinding(address: string): Promise<{ check: string; severity: string }> {
  const token = new URL(address).searchParams.get("token");
  const response = await fetch(new URL("/api/checks", address), {
    headers: { authorization: `Bearer ${token}` },
  });
  const { checks } = (await response.json()) as {
    checks: { check: string; default_severity: string; overridable: boolean }[];
  };
  const [widest] = [...checks].sort((a, b) => b.check.length - a.check.length);
  if (widest === undefined) throw new Error("the server knows no check");
  const words = widest.overridable ? ["error", "warning", "info"] : [widest.default_severity];
  const [severity = widest.default_severity] = words.sort((a, b) => b.length - a.length);
  return { check: widest.check, severity };
}

/** Every reply to `path` the page reads from now on, its first finding filed as `widest` says. */
async function filedAs(page: Page, path: string, widest: { check: string; severity: string }) {
  await page.route(
    (url) => url.pathname === path,
    async (route) => {
      const response = await route.fetch();
      const reply = (await response.json()) as { findings: { check: string; severity: string }[] };
      const [first] = reply.findings;
      if (first !== undefined) Object.assign(first, widest);
      await route.fulfill({ response, json: reply });
    },
  );
}

/** How far a row's severity word reaches past what its cell shows, in px: the word's own box
 * against its cell's, less the cell's padding. An ellipsis cuts what is drawn, not the box, which is
 * what this measures. Zero or less is a word drawn whole. */
function wordPast(row: Locator): Promise<number> {
  return row.locator(".severity-word").evaluate((word) => {
    const cell = word.closest('[role="rowheader"], [role="gridcell"]');
    if (cell === null) throw new Error("the word stands in no cell");
    const inside = cell.getBoundingClientRect().right;
    const padding = Number.parseFloat(getComputedStyle(cell).paddingRight);
    return word.getBoundingClientRect().right - (inside - padding);
  });
}

for (const width of [1280, 375]) {
  test(`the longest check's severity word is drawn whole in the Findings table and in Compare's, ${width}px wide`, async ({
    page,
    gui,
  }) => {
    const widest = await widestFinding(gui.address);
    // A baseline of the copy as it is served, then two drifts: findings for the Findings tab, and
    // a changed interface for Compare's table (compare.spec.ts).
    dump(gui.directory, "demo.ddd.json", "baseline.json");
    await changedAndAnalysed(gui, () => {
      drift(gui.directory);
      driftDatatypeIn(gui.directory, SENSOR_HUB, "ValueA", "uint16");
    });
    await filedAs(page, "/api/findings", widest);
    await filedAs(page, "/api/compare", widest);
    await page.setViewportSize({ width, height: 720 });
    const named = new RegExp(`${widest.check} ${widest.severity}`);

    await page.goto(gui.address);
    await page.getByRole("link", { name: "Findings", exact: true }).click();
    const finding = page.getByRole("row", { name: named });
    await expect(finding).toBeVisible();
    expect(await wordPast(finding)).toBeLessThanOrEqual(0);

    await page.getByRole("link", { name: "Compare" }).click();
    await page.getByRole("textbox", { name: "Baseline" }).fill("baseline.json");
    await page.getByRole("button", { name: "Compare" }).click();
    const compared = page.getByRole("grid", { name: "Findings" }).getByRole("row", { name: named });
    await expect(compared).toBeVisible();
    expect(await wordPast(compared)).toBeLessThanOrEqual(0);
  });
}

test("a search's Enter moves the view at once under reduced motion", async ({ page, gui }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(gui.address);
  await expect(page.locator(".module").first()).toBeVisible();
  const canvas = page.getByRole("region", { name: "Modules" });
  const box = await canvas.boundingBox();
  if (box === null) throw new Error("the canvas draws no box");
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.wheel(0, 300);
  const search = page.getByRole("textbox", { name: "Search modules" });
  await search.fill("Sensor");
  // The viewport's transform is sampled every frame for 600 ms from the keypress: a flight would
  // pass through several, a jump is one.
  await expect(page.locator(".react-flow__viewport")).toBeVisible();
  const seen = await page.evaluate(async () => {
    const viewport = document.querySelector(".react-flow__viewport") as HTMLElement;
    const transforms = new Set<string>();
    const start = performance.now();
    const sample = () => {
      transforms.add(viewport.style.transform);
      if (performance.now() - start < 600) requestAnimationFrame(sample);
    };
    sample();
    const field = document.querySelector('input[aria-label="Search modules"]') as HTMLElement;
    field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    await new Promise((done) => setTimeout(done, 650));
    return transforms.size;
  });
  expect(seen).toBeLessThanOrEqual(2);
});
