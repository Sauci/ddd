import { cpSync, mkdirSync, readFileSync, statSync, utimesSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { Locator, Page } from "@playwright/test";
import { unbuilt } from "../playwright.setup";
import {
  CONTROLLER,
  crowd,
  drift,
  driftDatatypeIn,
  driftFactor,
  driftIn,
  driftMax,
  driftMaxUnseen,
  failing,
  held,
  readAsText,
  renameValueA,
  replaced,
  restamp,
  SENSOR_HUB,
  SERVER_FAILED,
  typeCurveA,
  USER_INTERFACE,
  unstamp,
  widenBlockA,
  writeBlockAInit,
  writeUnseen,
} from "./demo";
import {
  besideTheJourney,
  caughtUpAfter,
  changedAndAnalysed,
  expect,
  type Gui,
  socketsTold,
  test,
} from "./fixtures";

/** A route the page never asks on its own (no caller in gui/src), so that only the asks below
 * are counted - and one the server answers: refused 401 here, since `fetch` below sends no
 * token. */
const UNASKED = "/api/checks";

/** The other route the page never asks, asked beside `UNASKED` to show that `failing` and `held`
 * leave alone a path they were not given: the server refuses it 401 too. */
const BESIDE = "/api/dictionary";

type Asked = { status: number; message: string | null } | "no answer";

/** `path` asked from inside the page, by a plain `fetch` from its own origin that carries no
 * token: the answer's status and message, or "no answer" where the fetch was rejected. */
function askedFromPage(page: Page, path: string): Promise<Asked> {
  return page.evaluate(async (path) => {
    try {
      const response = await fetch(path);
      const body: unknown = await response.json().catch(() => null);
      const message =
        typeof body === "object" &&
        body !== null &&
        "message" in body &&
        typeof body.message === "string"
          ? body.message
          : null;
      return { status: response.status, message };
    } catch {
      return "no answer" as const;
    }
  }, path);
}

test("a request failed with the server's own error answer, then let through", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await expect(page.getByRole("button", { name: "Controller", exact: true })).toBeVisible();
  const failed = await failing(page, UNASKED, "http", 1);
  // A path it was not given reaches the server, which refuses it, and is not counted.
  expect(await askedFromPage(page, BESIDE)).toMatchObject({ status: 401 });
  expect(failed()).toBe(0);
  expect(await askedFromPage(page, UNASKED)).toEqual({ status: 500, message: SERVER_FAILED });
  expect(failed()).toBe(1);
  // Past its one failure the ask reaches the server, which refuses it: no token was sent.
  expect(await askedFromPage(page, UNASKED)).toMatchObject({ status: 401 });
  expect(failed()).toBe(1);
});

test("a request failed with no answer, every time, matched by a pattern", async ({ page, gui }) => {
  await page.goto(gui.address);
  await expect(page.getByRole("button", { name: "Controller", exact: true })).toBeVisible();
  // The `g` flag makes a pattern's own `test` go on from where it last stopped: `failing` tries
  // it afresh for every request all the same.
  const failed = await failing(page, /^\/api\/checks$/g, "network");
  expect(await askedFromPage(page, UNASKED)).toBe("no answer");
  expect(await askedFromPage(page, UNASKED)).toBe("no answer");
  expect(failed()).toBe(2);
  // A path the pattern does not match reaches the server, which refuses it, and is not counted.
  expect(await askedFromPage(page, BESIDE)).toMatchObject({ status: 401 });
  expect(failed()).toBe(2);
});

test("the copy served is the one its journey changed, as the server reads it", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", (directory) => {
    const project = join(directory, "demo.ddd.json");
    const text = readFileSync(project, "utf8");
    writeFileSync(
      project,
      replaced(project, text, '"name": "DemoDevice"', '"name": "ChangedDevice"'),
    );
  });
  await page.goto(gui.address);
  await expect(page.getByRole("button", { name: "ChangedDevice", exact: true })).toBeVisible();
});

/** The demo's own name, `DemoDevice`, replaced in its copy by `name`. */
function renamedTo(name: string): (directory: string) => void {
  return (directory) => {
    const project = join(directory, "demo.ddd.json");
    const text = readFileSync(project, "utf8");
    writeFileSync(project, replaced(project, text, '"name": "DemoDevice"', `"name": "${name}"`));
  };
}

test("two copies asked for at once are served from two directories, each with its own change", async ({
  page,
  copiedGui,
}) => {
  const [first, second] = await Promise.all([
    copiedGui("demo", renamedTo("FirstDevice")),
    copiedGui("demo", renamedTo("SecondDevice")),
  ]);
  expect(first.directory).not.toBe(second.directory);
  await page.goto(first.address);
  await expect(page.getByRole("button", { name: "FirstDevice", exact: true })).toBeVisible();
  await page.goto(second.address);
  await expect(page.getByRole("button", { name: "SecondDevice", exact: true })).toBeVisible();
});

/** How far what a start is given back may fall short of the time the journey saw it take. The
 * journey reads the clock as the copy's change returns and as the start returns, and
 * `besideTheJourney` as the start begins and as it ends; between the journey's reading and the
 * fixture's next to it, only microtasks run, no I/O and no timer, so the two are a millisecond or
 * two apart on a quiet machine. A garbage collection, or a busy runner pausing the worker, can
 * stretch that. A start of the demo takes more than 200 ms even on a fast machine, so a fixture
 * that gave back a tenth of its time would fall short by more than this. */
const MARGIN_MS = 100;

test("a server a journey starts takes nothing of the journey's own time", async ({ copiedGui }) => {
  // Given time of its own while it starts, the journey is given back the time the start took, at
  // most that and at least that less MARGIN_MS: what is left of the journey's own time is what was
  // left before it. The start is timed from the moment the copy's change has returned, `copiedGui`
  // starting the server right after it, to the moment the start returns.
  const own = test.info().timeout;
  let changed = 0;
  await copiedGui("demo", () => {
    changed = Date.now();
  });
  const took = Date.now() - changed;
  const given = test.info().timeout - own;
  expect(given).toBeGreaterThanOrEqual(took - MARGIN_MS);
  expect(given).toBeLessThanOrEqual(took);
  // Two at once, which run side by side: what they took together is given back once. Both copies
  // are made and changed before either server starts, so what they took is timed from the second
  // change.
  const before = test.info().timeout;
  const changes: number[] = [];
  const change = () => {
    changes.push(Date.now());
  };
  await Promise.all([copiedGui("demo", change), copiedGui("demo", change)]);
  const together = Date.now() - Math.max(...changes);
  const back = test.info().timeout - before;
  expect(changes).toHaveLength(2);
  expect(back).toBeGreaterThanOrEqual(together - MARGIN_MS);
  expect(back).toBeLessThanOrEqual(together);
});

test("a wait beside the journey keeps all of its time while another given time beside it ends", async () => {
  // A stand-in for the journey's own time, 2 s, read and set as `besideTheJourney` reads and sets
  // a test's. A wait given 4 s beside it, then another given 3 s: the first ends while the second
  // still runs, and nothing is taken back, so that the second keeps all it was given however late
  // in the first one's time it began. As the second ends, the journey has its own time again and
  // no more than what the two took together. They take too little here, less than MARGIN_MS, to
  // show that what they took is given: the journey above shows that, of a start.
  const journey = {
    timeout: 2000,
    setTimeout(timeout: number) {
      this.timeout = timeout;
    },
  };
  let endFirst = (): void => undefined;
  let endSecond = (): void => undefined;
  const begun = Date.now();
  const first = besideTheJourney(
    journey,
    4000,
    () =>
      new Promise<void>((resolve) => {
        endFirst = resolve;
      }),
  );
  const second = besideTheJourney(
    journey,
    3000,
    () =>
      new Promise<void>((resolve) => {
        endSecond = resolve;
      }),
  );
  expect(journey.timeout).toBe(2000 + 4000 + 3000);
  endFirst();
  await first;
  expect(journey.timeout).toBe(2000 + 4000 + 3000);
  endSecond();
  await second;
  const took = Date.now() - begun;
  expect(journey.timeout - 2000).toBeGreaterThanOrEqual(took - MARGIN_MS);
  expect(journey.timeout - 2000).toBeLessThanOrEqual(took);
});

test("a copy of the layout example is served with the plugin its project names beside it", async ({
  page,
  copiedGui,
}) => {
  // The project loads `../plugins/ddd_layout.py`. A key above the project's `max_key` is a finding
  // only that plugin's own check files, `layout/key-out-of-range`: a copy served with no plugin
  // beside it lists `plugin-not-found` and `unknown-extension` instead, and never this.
  const gui = await copiedGui("layout", (directory) => {
    const storage = join(directory, "storage.ddd.json");
    const before = readFileSync(storage, "utf8");
    const moved = before.replace('"key": 12', '"key": 5000');
    if (moved === before) throw new Error(`EngineHours carries no key 12 in ${storage}`);
    writeFileSync(storage, moved);
  });
  await page.goto(gui.address);
  await page.getByRole("link", { name: "Findings" }).click();
  await expect(
    page.getByRole("gridcell", {
      name: "'EngineHours' claims key 5000, above the project's max_key of 4095",
      exact: true,
    }),
  ).toBeVisible();
});

test("a request held until released is answered then, and the next goes straight through", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await expect(page.getByRole("button", { name: "Controller", exact: true })).toBeVisible();
  const release = await held(page, UNASKED);
  let firstAnswered = false;
  let secondAnswered = false;
  const first = askedFromPage(page, UNASKED).then((asked) => {
    firstAnswered = true;
    return asked;
  });
  const second = askedFromPage(page, UNASKED).then((asked) => {
    secondAnswered = true;
    return asked;
  });
  try {
    // The second ask is past the hold, and the server answers it - refused 401, since `fetch` in
    // askedFromPage sends no token - while the first still waits for its release. Waited for a
    // bounded time: an ask held too would never be answered.
    await expect.poll(() => secondAnswered, { timeout: 5000 }).toBe(true);
    expect(await second).toMatchObject({ status: 401 });
    expect(firstAnswered).toBe(false);
  } finally {
    release();
  }
  expect(await first).toMatchObject({ status: 401 });
});

test("every request held, with every, until released", async ({ page, gui }) => {
  await page.goto(gui.address);
  await expect(page.getByRole("button", { name: "Controller", exact: true })).toBeVisible();
  // Every answer the hold lets go is read on its way to the page, so the asks it held are counted
  // once all are answered, whatever came first.
  let through = 0;
  const release = await held(page, /^\/api\/checks$/, {
    every: true,
    onAnswer: () => {
      through += 1;
    },
  });
  let answers = 0;
  const asks = [askedFromPage(page, UNASKED), askedFromPage(page, UNASKED)].map((ask) =>
    ask.then((asked) => {
      answers += 1;
      return asked;
    }),
  );
  try {
    // A third ask of another path is answered while both are held: the page and the server work,
    // and the hold has fetched neither answer yet.
    expect(await askedFromPage(page, BESIDE)).toMatchObject({ status: 401 });
    expect(answers).toBe(0);
    expect(through).toBe(0);
  } finally {
    release();
  }
  for (const asked of await Promise.all(asks)) expect(asked).toMatchObject({ status: 401 });
  // Both were held: an ask let past the hold reaches the page without being read on the way.
  expect(through).toBe(2);
});

test("a held request's answer is read before the page is handed it", async ({ page, gui }) => {
  await page.goto(gui.address);
  await expect(page.getByRole("button", { name: "Controller", exact: true })).toBeVisible();
  // The answer, once read, is kept until the journey lets it go: what the page has meanwhile is
  // what it was handed before the answer was read.
  let read: number | null = null;
  let letGo = (): void => undefined;
  const kept = new Promise<void>((resolve) => {
    letGo = resolve;
  });
  const release = await held(page, (url) => url.pathname === UNASKED, {
    onAnswer: async (response) => {
      read = response.status();
      await kept;
    },
  });
  let answered = false;
  const asked = askedFromPage(page, UNASKED).then((answer) => {
    answered = true;
    return answer;
  });
  try {
    release();
    await expect.poll(() => read, { timeout: 5000 }).toBe(401);
    // An ask of another path, there and back from the page while the answer is kept: an answer
    // handed to the page before it was read, and so before that ask was sent, has had all of that
    // round trip to arrive.
    expect(await askedFromPage(page, BESIDE)).toMatchObject({ status: 401 });
    expect(answered).toBe(false);
  } finally {
    letGo();
  }
  expect(await asked).toMatchObject({ status: 401 });
});

test("a file restamped has a later modification time and the same bytes", async ({ gui }) => {
  const path = join(gui.directory, CONTROLLER);
  const bytes = readFileSync(path);
  // An old stamp first, so that the move is measurable on any file system's resolution.
  const old = new Date(2000, 0, 1);
  utimesSync(path, old, old);
  restamp(gui.directory, CONTROLLER);
  expect(statSync(path).mtimeMs).toBeGreaterThan(old.getTime() + 1000);
  expect(readFileSync(path).equals(bytes)).toBe(true);
});

test("a file written unseen keeps its stamp and its directory's, and holds the new bytes", async ({
  gui,
}) => {
  // The watcher stamps the directory the demo's `components/*.ddd.json` expands in as well as the
  // file (`Revision.watched`, session.py), and a rename into a directory moves its time: both
  // stamps are as they were, to the nanosecond, so only a fresh read of the file sees the write.
  const path = join(gui.directory, CONTROLLER);
  const directory = join(gui.directory, "components");
  const original = readFileSync(path, "utf8");
  const changed = original.replace(
    '"description": "Consumes the raw values and produces the derived ones"',
    '"description":"Consumes the raw values and produces the derived ones."',
  );
  expect(changed).not.toBe(original);
  const fileBefore = statSync(path, { bigint: true });
  const directoryBefore = statSync(directory, { bigint: true });
  writeUnseen(gui.directory, CONTROLLER, changed);
  const fileAfter = statSync(path, { bigint: true });
  const directoryAfter = statSync(directory, { bigint: true });
  expect([fileAfter.mtimeNs, fileAfter.size]).toEqual([fileBefore.mtimeNs, fileBefore.size]);
  expect([directoryAfter.mtimeNs, directoryAfter.size]).toEqual([
    directoryBefore.mtimeNs,
    directoryBefore.size,
  ]);
  expect(readFileSync(path, "utf8")).toBe(changed);
});

const EXAMPLES = fileURLToPath(new URL("../../examples/", import.meta.url));

/** A fresh copy of examples/demo under the test's own output directory, numbered by `name`, which
 * no server serves. */
function demoCopy(name: string): string {
  const directory = test.info().outputPath(name);
  cpSync(join(EXAMPLES, "demo"), directory, { recursive: true });
  return directory;
}

/** The first `from` within the object of `variable`'s declaration in `file` of `directory`, or with
 * `variable` null every `from` of the file, made `to` through `replaced`: what a helper looks for
 * there taken away before it looks, and a throw where there is none to take. */
function takenFrom(
  directory: string,
  file: string,
  variable: string | null,
  from: string,
  to: string,
): void {
  const path = join(directory, file);
  const text = readFileSync(path, "utf8");
  const every = new RegExp(from.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "g");
  writeFileSync(
    path,
    variable === null ? replaced(path, text, every, to) : replaced(path, text, from, to, variable),
  );
}

/** What `act` threw, as its message says it; that it threw nothing, where it did not. */
function thrownBy(act: () => unknown): string {
  try {
    act();
  } catch (error) {
    return String(error);
  }
  return "nothing thrown";
}

/** A helper that edits a file of the demo by what it finds there; what it is to find, by the file,
 * the declaration (none for the whole file) and the text it is taken out of; and what the helper
 * says it looked for. */
interface Edit {
  helper: string;
  file: string;
  variable: string | null;
  from: string;
  act: (directory: string) => unknown;
  sought: string;
}

const EDITS: Edit[] = [
  {
    helper: "drift",
    file: CONTROLLER,
    variable: "ValueA",
    from: '"unit"',
    act: drift,
    sought: '"unit"',
  },
  {
    helper: "driftDatatypeIn",
    file: CONTROLLER,
    variable: "ValueA",
    from: '"datatype"',
    act: (directory) => driftDatatypeIn(directory, CONTROLLER, "ValueA", "uint16"),
    sought: '"datatype"',
  },
  {
    helper: "driftFactor",
    file: CONTROLLER,
    variable: "ValueA",
    from: '"factor"',
    act: (directory) => driftFactor(directory, CONTROLLER, "ValueA", 0.25),
    sought: '"factor"',
  },
  {
    helper: "driftMax",
    file: CONTROLLER,
    variable: "ValueA",
    from: '"max"',
    act: (directory) => driftMax(directory, CONTROLLER, "ValueA", 50),
    sought: '"max"',
  },
  {
    helper: "driftMaxUnseen",
    file: CONTROLLER,
    variable: "ValueA",
    from: '"max"',
    act: (directory) => driftMaxUnseen(directory, CONTROLLER, "ValueA", 90),
    sought: '"max"',
  },
  {
    helper: "unstamp",
    file: SENSOR_HUB,
    variable: "ValueA",
    from: '"id"',
    act: (directory) => unstamp(directory, SENSOR_HUB, "ValueA"),
    sought: '"id"',
  },
  {
    helper: "writeBlockAInit",
    file: USER_INTERFACE,
    variable: "BlockA",
    from: '"init"',
    act: (directory) => writeBlockAInit(directory, [1, 2, 3, 4, 5, 6, 7, 8]),
    sought: '"init"',
  },
  {
    helper: "widenBlockA",
    file: USER_INTERFACE,
    variable: "BlockA",
    from: '"dimensions"',
    act: widenBlockA,
    sought: '"dimensions"',
  },
  {
    helper: "renameValueA",
    file: CONTROLLER,
    variable: null,
    from: '"ValueA"',
    act: (directory) => renameValueA(directory, "ValueZ"),
    sought: '"ValueA"',
  },
  {
    helper: "readAsText",
    file: CONTROLLER,
    variable: "ValueA",
    from: '"ValueA"',
    act: (directory) => readAsText(directory, CONTROLLER, "ValueA"),
    sought: "ValueA",
  },
  {
    helper: "typeCurveA",
    file: CONTROLLER,
    variable: "CurveA",
    from: '"unit"',
    act: typeCurveA,
    sought: "unit",
  },
];

test("a helper that edits a file throws where what it looks for is not there, naming the file and it", () => {
  // Taken out of the one declaration the helper edits: a key it does not state is not looked for
  // in the next declaration of the file, which states it.
  for (const { helper, file, variable, from, act, sought } of EDITS) {
    const directory = demoCopy(helper);
    takenFrom(directory, file, variable, from, from.replace(/^"(.*)"$/, '"$1Gone"'));
    const path = join(directory, file);
    const before = readFileSync(path);
    const said = thrownBy(() => act(directory));
    expect(said, helper).toContain(path);
    expect(said, helper).toContain(sought);
    expect(readFileSync(path).equals(before), `${helper} wrote ${path}`).toBe(true);
  }
});

test("a helper that would write a file as it stands throws, naming the file and what it found", () => {
  // Controller's ValueA states the unit % and the greatest limit 100: either written again, the
  // file would be written back as it was.
  const directory = demoCopy("unchanged");
  const cases: [string, () => unknown, string][] = [
    ["driftIn", () => driftIn(directory, CONTROLLER, "ValueA", "%"), '"unit"'],
    ["driftMax", () => driftMax(directory, CONTROLLER, "ValueA", 100), '"max"'],
  ];
  for (const [helper, act, sought] of cases) {
    const path = join(directory, CONTROLLER);
    const before = readFileSync(path);
    const said = thrownBy(act);
    expect(said, helper).toContain(path);
    expect(said, helper).toContain(sought);
    expect(readFileSync(path).equals(before), `${helper} wrote ${path}`).toBe(true);
  }
});

/** The entry of the demo's controller, in the copy at `path`, whose definition is named `name`. */
function entryOf(path: string, name: string): { scope: string; definition: { init?: unknown } } {
  const data = JSON.parse(readFileSync(path, "utf8"));
  return data.component.interface.find(
    (entry: { definition: { name: string } }) => entry.definition.name === name,
  );
}

test("an edit within a declaration reaches no key beside the object naming it, nor the next one's", () => {
  const directory = demoCopy("beside");
  const path = join(directory, CONTROLLER);
  const text = readFileSync(path, "utf8");
  // ValueA's scope is stated by the entry around its definition, beside it, and the next entry,
  // ValueB's, states one too: neither is in reach, and the file stays as it was, since nothing is
  // written.
  const said = thrownBy(() =>
    writeFileSync(path, replaced(path, text, /"scope": "input"/, '"scope": "output"', "ValueA")),
  );
  expect(said).toBe(
    `Error: nothing between the braces of the object naming ValueA in ${path} matches ` +
      '/"scope": "input"/',
  );
  expect(entryOf(path, "ValueB").scope).toBe("input");
  expect(readFileSync(path, "utf8")).toBe(text);
});

test("an edit within a declaration reaches a key it states after a name nested in it", () => {
  const directory = demoCopy("nested");
  const path = join(directory, CONTROLLER);
  const text = readFileSync(path, "utf8");
  // StateA states its init after its conversion, whose enumeration is named in an object of its
  // own within StateA's: in reach, and StateA's init alone is written.
  writeFileSync(path, replaced(path, text, '"init": 0,', '"init": 2,', "StateA"));
  expect(entryOf(path, "StateA").definition.init).toBe(2);
  const kept = JSON.parse(text);
  for (const entry of kept.component.interface) {
    if (entry.definition.name === "StateA") entry.definition.init = 2;
  }
  expect(JSON.parse(readFileSync(path, "utf8"))).toEqual(kept);
});

test("an edit within a name the file states twice is refused, saying how often", () => {
  const directory = demoCopy("twice");
  const path = join(directory, CONTROLLER);
  // ValueA's conversion named StateA too, ahead of StateA's own declaration: the first object
  // stating the name is that conversion, which has a kind of its own.
  const conversion = '"conversion": { "kind": "linear", "factor": 0.5 },';
  const named = '"conversion": { "name": "StateA", "kind": "linear", "factor": 0.5 },';
  writeFileSync(path, replaced(path, readFileSync(path, "utf8"), conversion, named));
  const text = readFileSync(path, "utf8");
  // StateA's kind asked for: neither object is chosen, and nothing is written.
  const said = thrownBy(() =>
    writeFileSync(path, replaced(path, text, /"kind": "[a-z]+"/, '"kind": "parameter"', "StateA")),
  );
  expect(said).toBe(`Error: ${path} states the name StateA 2 times`);
  expect(readFileSync(path, "utf8")).toBe(text);
});

/** The state `gui`'s server answers, as the page asks for it: at once when it opens, then past the
 * `version` it has, as soon as there is another. */
async function stateOf(
  gui: Gui,
  version?: number,
): Promise<{ version: number; revision: number; analysing: boolean; counts: { error: number } }> {
  const token = new URL(gui.address).searchParams.get("token");
  const headers = { authorization: `Bearer ${token}` };
  const after = version === undefined ? "" : `?after=${version}`;
  return (await fetch(new URL(`/api/state${after}`, gui.address), { headers })).json();
}

/** Resolves with an analysis of `gui`'s project just begun: a new stamp on a file has the server
 * begin one at its next look. Over a component of thousands of declarations (`crowd`) it goes on
 * long enough for a journey's change to come in its midst, its files already read. A machine that
 * takes more than a second over it has the server look again before it ends, see the change, and
 * say that it is analysing until that is read too: a helper that did not wait for the first
 * analysis would not be caught there. */
async function analysisBegun(gui: Gui): Promise<void> {
  const { version } = await stateOf(gui);
  restamp(gui.directory, SENSOR_HUB);
  expect(await stateOf(gui, version)).toMatchObject({ analysing: true });
}

test("a change made and analysed has been read by the server by the time the journey goes on", async ({
  gui,
}) => {
  const read = readFileSync(join(gui.directory, CONTROLLER));
  const before = await stateOf(gui);
  const answer = await changedAndAnalysed(gui, () => drift(gui.directory));
  // Asked once, and nothing waited for: the drift's own disagreement is among the errors already.
  const after = await stateOf(gui);
  expect(after.revision).toBeGreaterThan(before.revision);
  expect(after.counts.error).toBeGreaterThan(before.counts.error);
  // What the change answers is the journey's, here the file as it was before.
  expect(answer.equals(read)).toBe(true);
});

test("a change that adds a file is waited for through both of the analyses it takes", async ({
  copiedGui,
}) => {
  // A file no analysis has read: the revision that finds it under `components/*.ddd.json` is
  // published asking for another (`_finished`, session.py), and a page opened between the two
  // would have the second land under it. Over a component of thousands of declarations the second
  // takes long enough for a state asked for meanwhile to say that it is under way.
  const gui = await copiedGui("demo", (directory) => crowd(directory, 4000));
  const before = await stateOf(gui);
  await changedAndAnalysed(gui, () =>
    writeFileSync(
      join(gui.directory, "components", "spare.ddd.json"),
      JSON.stringify({ component: { name: "Spare", interface: [] } }),
    ),
  );
  expect(await stateOf(gui)).toMatchObject({ revision: before.revision + 2, analysing: false });
});

test("a change made in the midst of an analysis is waited for past that one, which has not read it", async ({
  copiedGui,
}) => {
  const gui = await copiedGui("demo", (directory) => crowd(directory, 4000));
  const before = await stateOf(gui);
  await analysisBegun(gui);
  await changedAndAnalysed(gui, () => drift(gui.directory));
  // Asked once, and nothing waited for.
  expect((await stateOf(gui)).counts.error).toBeGreaterThan(before.counts.error);
});

/** Controller's file saved half-written, from outside: it does not load, and the page names it
 * under its masthead, the name leading to why, as soon as the state it follows does
 * (`unloaded`). */
function halved(gui: Gui): void {
  const path = join(gui.directory, CONTROLLER);
  const bytes = readFileSync(path);
  writeFileSync(path, bytes.subarray(0, Math.floor(bytes.length / 2)));
}

/** Controller's file where the page names it as one that did not load. */
function unloaded(page: Page): Locator {
  return page.getByRole("status").getByRole("link", { name: "controller.ddd.json" });
}

test("a page waited for names the file a save from outside left unloaded by the time the journey goes on, which a wait on the server alone does not give", async ({
  page,
  gui,
}) => {
  await page.goto(gui.address);
  await expect(page.getByRole("button", { name: "Controller", exact: true })).toBeVisible();
  await caughtUpAfter(page, gui, () => halved(gui));
  // Looked at once, and nothing waited for.
  expect(await unloaded(page).count()).toBe(1);
});

test("a page is waited for past an analysis under way as the journey acts, which has not read what it did", async ({
  page,
  copiedGui,
}) => {
  const gui = await copiedGui("demo", (directory) => crowd(directory, 4000));
  await page.goto(gui.address);
  await expect(page.getByRole("button", { name: "Controller", exact: true })).toBeVisible();
  await analysisBegun(gui);
  await caughtUpAfter(page, gui, () => halved(gui));
  // Looked at once, and nothing waited for.
  expect(await unloaded(page).count()).toBe(1);
});

/** A file at `path` under `root`, written with nothing in it and dated `seconds` past an hour of
 * 2001: far from now, and in whole seconds, which every file system keeps. */
function dated(root: string, path: string, seconds: number): void {
  const file = join(root, path);
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, "");
  const time = 1_000_000_000 + seconds;
  utimesSync(file, time, time);
}

test("a run over compiled pages missing, or older than a file of their sources, is refused", () => {
  const root = test.info().outputPath("built");
  const gui = join(root, "gui");
  const pages = join(root, "static");
  // What is weighed: the page's entry, its sources - `src/api/types.ts` among them, which
  // re-exports types alone and which no build opens - the files copied beside it, the manifest and
  // lock file of the packages, the configurations of the compiler and of Vite, and the walk writing
  // the licences. And what is not, none of which a build opens: a test, a story, the sample answers
  // the stories draw from, a declaration file, and the types `npm run schemas` writes anew at each
  // run.
  const weighed = [
    "index.html",
    "package.json",
    "package-lock.json",
    "tsconfig.json",
    "vite.config.ts",
    "scripts/licenses.mjs",
    "src/main.tsx",
    "src/lib/layout.ts",
    "src/api/types.ts",
    "public/pressable.css",
  ];
  const unread = [
    "src/lib/layout.test.ts",
    "src/views/Panel.test.tsx",
    "src/views/Panel.stories.tsx",
    "src/stories/fixtures.ts",
    "src/vite-env.d.ts",
    "src/generated/api.ts",
  ];
  for (const path of [...weighed, ...unread]) dated(gui, path, 0);
  expect(unbuilt(gui, pages)).toBe(
    "There are no compiled pages in ../static for the journeys to drive: run npm run build.",
  );
  // Built after all of them: the pages, the files copied beside them and the licences.
  const built = ["index.html", "assets/index.js", "pressable.css", "third-party-licenses.txt"];
  for (const path of built) dated(pages, path, 10);
  expect(unbuilt(gui, pages)).toBeUndefined();
  for (const path of unread) dated(gui, path, 20);
  expect(unbuilt(gui, pages)).toBeUndefined();
  // Dated at the very instant of the pages: the clock that dates a file can give two writes one
  // time, as it gives a build's own index.html and the last of its assets, and a build reads its
  // sources before it writes the pages.
  for (const path of weighed) dated(gui, path, 10);
  expect(unbuilt(gui, pages)).toBeUndefined();
  for (const path of weighed) dated(gui, path, 0);
  for (const path of weighed) {
    dated(gui, path, 20);
    expect(unbuilt(gui, pages), path).toBe(
      `A file of the sources of the compiled pages in ../static, ${path}, was written after them, ` +
        "and the journeys drive the pages, not their sources: run npm run build.",
    );
    dated(gui, path, 0);
  }
});

test("how the machine's sockets stand is told by Windows' own programs, or that they are not there", async ({
  gui,
}) => {
  let [given, kept, sockets] = socketsTold().map(([, told]) => told);
  if (process.platform === "win32") {
    // The first netsh on a machine can take longer than the ten seconds each program is given,
    // and the helper then says so. That alone is asked again, within the journey's own time; any
    // other answer is judged as it came.
    const outlasted = (told: string | undefined) => /^spawnSync \S+ ETIMEDOUT, /.test(told ?? "");
    await expect
      .poll(
        () => {
          if ([given, kept, sockets].some(outlasted)) {
            [given, kept, sockets] = socketsTold().map(([, told]) => told);
          }
          return [given, kept, sockets].filter(outlasted);
        },
        { timeout: 45_000 },
      )
      .toEqual([]);
    // The first port given out and how many there are, in whatever words; a table of the ranges
    // kept back, which may have none; and the journey's own server among the sockets.
    expect(given).toMatch(/^ended with 0, \d+ lines\n.*\d{4,5}\D+\d{3,5}/s);
    expect(kept).toMatch(/^ended with 0, \d+ lines\n\s*\S/);
    expect(sockets).toContain(new URL(gui.address).host);
  } else {
    for (const told of [given, kept]) expect(told).toBe("spawnSync netsh ENOENT, 0 lines\n");
    // Other systems have a netstat of their own, or none.
    expect(sockets).toMatch(/^(ended with \d+|spawnSync netstat ENOENT), \d+ lines\n/);
  }
});

test("the browser asks Windows for no random port, and switches off all that Playwright does", async ({
  browser,
}) => {
  const session = await browser.newBrowserCDPSession();
  const { commandLine } = await session.send("SystemInfo.getInfo");
  // Playwright's own list, and the journeys' (playwright.config.ts), which Chromium takes alone.
  const lists = [...commandLine.matchAll(/--disable-features=(\S+)/g)].map(([, names]) => names);
  expect(lists).toHaveLength(2);
  // Once Playwright names it too, from 1.65 on, the journeys' list goes, and this test with it.
  expect(lists[1]).toBe(`${lists[0]},TcpPortRandomizationWin`);
});

test("a string that is not a pathname is refused, rather than holding or failing nothing", async ({
  page,
}) => {
  // A glob, as a route of Playwright's own takes one: a pathname no request has.
  const refusal = new Error(
    '"**/api/units" matches no request: a string is a pathname, starting with /, never a glob',
  );
  await expect(held(page, "**/api/units")).rejects.toThrow(refusal);
  await expect(failing(page, "**/api/units", "http")).rejects.toThrow(refusal);
});

test("the browser ddd gui opens is handed a one-time sign-in address of its own", async ({
  openedGui,
}) => {
  const printed = new URL(openedGui.address);
  const handed = new URL(await openedGui.opened());
  // `launched` (server.py) hands the opener this server's own address with a one-time code of
  // `TOKEN_BYTES`' 43 characters, never the token the printed address carries.
  expect(handed.origin).toBe(printed.origin);
  expect(handed.pathname).toBe("/open");
  expect(handed.searchParams.get("code")).toMatch(/^[A-Za-z0-9_-]{43}$/);
  expect(handed.searchParams.get("token")).toBeNull();
  expect(handed.searchParams.get("code")).not.toBe(printed.searchParams.get("token"));
});
