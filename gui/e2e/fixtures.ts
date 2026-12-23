import { type ChildProcess, spawn, spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { delimiter, join } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { test as base, errors, expect, type Page, type TestInfo } from "@playwright/test";
import { twoFrames } from "./demo";

const EXAMPLES = fileURLToPath(new URL("../../examples/", import.meta.url));
const GENERATE_PROJECT = fileURLToPath(new URL("../../tools/generate_project.py", import.meta.url));

/** An example the journeys serve a copy of: its directory under examples/, and its project. */
interface Example {
  directory: string;
  project: string;
  /** Directories of examples/ that its project names by a path beside its own directory, such as
   * the `../plugins/ddd_layout.py` of `LAYOUT`: copied beside the copy, so that the path resolves
   * there. Only `copiedGui` honours it: `started` and `mappedGui`, which serve an example as it
   * stands, copy the example's own directory alone. */
  beside?: readonly string[];
}

const DEMO: Example = { directory: "demo", project: "demo.ddd.json" };
/** The example with a units file, which the journeys of units rename and describe units in. */
const VOCABULARY: Example = { directory: "vocabulary", project: "project.ddd.json" };
/** The example with all three kinds of type, which the journeys of types change. */
const STRUCTURES: Example = { directory: "structures", project: "project.ddd.json" };
/** The one example whose project loads a plugin - examples/plugins/ddd_layout.py, by a path beside
 * its own directory - and so the one in which a plugin's own rules file findings. */
const LAYOUT: Example = { directory: "layout", project: "project.ddd.json", beside: ["plugins"] };

export interface Gui {
  /** The address ddd gui printed, token included. */
  address: string;
  /** The directory the server is started in and edits: a copy of an example, or the project
   * `generatedGui` or `chainedGui` generates, under this test's own output directory - or, for
   * `mappedGui`, a copy of the demo in a fresh directory on the drive `DDD_MAPPED_DRIVE` names. */
  directory: string;
  /** Stops the server; stopping twice is harmless. */
  stop: () => Promise<void>;
}

/** The examples a copy can be made of, by the name `copiedGui` takes. */
const EXAMPLES_BY_NAME = {
  demo: DEMO,
  vocabulary: VOCABULARY,
  structures: STRUCTURES,
  layout: LAYOUT,
} as const;

/** Serves a copy of an example changed before `ddd gui` starts, for a state no example has as it
 * stands: no project at all, no dictionary, a build record not used. `change` is awaited before the
 * server starts. The copy is under the test's own output directory, as `started` makes one,
 * numbered as it is asked for, so that no two copies of one test share a directory; the project is
 * named unless `named` is `false`. A copy of an example that names files beside its own directory
 * (`layout`) is made in a directory of its own name inside the numbered one, with those files
 * copied beside it, so that they are no more shared than the copy is. Every server it starts is
 * stopped when the test ends, one still starting then included. Each start has a time of its own
 * beside the journey's (`besideTheJourney`). */
export type CopiedGui = (
  example: keyof typeof EXAMPLES_BY_NAME,
  change: (directory: string) => void | Promise<void>,
  options?: { named?: boolean },
) => Promise<Gui>;

/**
 * `generatedGui`'s project: 20,000 declarations, every output without an id and half the inputs
 * unread: large enough that the analysis an edit starts runs long enough for a reader to see the
 * heading read "Updating the findings…" rather than turn back before a reader's eye catches it -
 * and findings enough, 25,000 of them, that the Findings tab's table is a window rather than a
 * page's worth of rows.
 */
const MANY: readonly string[] = [
  "--declarations",
  "20000",
  "--shape",
  "many",
  "--missing-ids",
  "1",
  "--unread",
  "0.5",
];

/**
 * `chainedGui`'s project: 4,000 declarations in the `chain` shape, 2,000 components each reading
 * the next one's output and the last reading the first's, a cycle the canvas's layout breaks into
 * one chain 2,000 deep. dagre overflows its stack in the layout worker on a chain that deep, and
 * the canvas is laid out in ranks only (`ranked`'s doc, gui/src/lib/layout.ts). In Chrome on the
 * Linux development PC a chain of 907 components is laid out in full and one of 908 in ranks
 * only: 2,000 is more than twice that, the room left for the Windows legs, whose limit is not
 * measured. Never `--unread`: it turns inputs into outputs, and the chain would break where it did.
 */
const CHAIN: readonly string[] = ["--declarations", "4000", "--shape", "chain"];

/** How long `tools/generate_project.py` may take to write a project (`generated`). A minute is far
 * more than the ~0.15 s either project takes (measured): long enough that a real run never trips
 * it, short enough that an interpreter stuck for some other reason does not hang the whole suite
 * behind one fixture. */
const GENERATE_WAIT_MS = 60_000;

/**
 * `tools/generate_project.py DIRECTORY` with `options` through `DDD_PYTHON`, into `directory`,
 * which must not exist yet - the way `demo.ts`'s own `dump` runs `ddd dump`: `generatedGui`'s
 * project unless told otherwise.
 */
function generated(directory: string, options: readonly string[] = MANY): void {
  const result = spawnSync(
    process.env.DDD_PYTHON ?? "python",
    [GENERATE_PROJECT, directory, ...options],
    { timeout: GENERATE_WAIT_MS },
  );
  // The timeout above kills the process on expiry and sets *both* `result.error` (`code:
  // "ETIMEDOUT"`) and `result.signal` - checked first, ahead of the plainer spawn failure below,
  // or a run merely slow would be misread as the interpreter never starting at all.
  if (result.error && (result.error as NodeJS.ErrnoException).code === "ETIMEDOUT") {
    throw new Error(
      `generate_project.py ${directory} did not finish within ${GENERATE_WAIT_MS / 1000} s`,
    );
  }
  // Spawning itself can otherwise fail - the interpreter named is not there at all - before
  // there is any status, signal or stderr to read; `result.error` is the only field set then
  // (with no signal, unlike the timeout above), and reading `result.stderr` as though it were
  // one throws "Cannot read properties of undefined", losing the ENOENT under a different error
  // entirely.
  if (result.error) {
    throw new Error(
      `generate_project.py ${directory} could not be started: ${result.error.message}`,
    );
  }
  // A signal from elsewhere - not the timeout above, already reported - ends the process without
  // a status - `status` is then `null`, and naming it would print "exited with null", true of
  // every signal alike.
  if (result.signal !== null) {
    throw new Error(`generate_project.py ${directory} was killed by ${result.signal}`);
  }
  if (result.status !== 0) {
    throw new Error(
      `generate_project.py ${directory} ${options.join(" ")} exited with ` +
        `${String(result.status)}: ${result.stderr.toString("utf8")}`,
    );
  }
}

/** A fresh copy of `example` made in `parent`, with whatever its project names beside its own
 * directory copied beside it. Answers the copy's directory: `parent` itself, or - where something
 * is to lie beside it - the directory of `parent` named for the example, so that the two lie side
 * by side in a `parent` no other copy shares. */
function copiedExample(example: Example, parent: string): string {
  const beside = example.beside ?? [];
  const directory = beside.length === 0 ? parent : join(parent, example.directory);
  cpSync(join(EXAMPLES, example.directory), directory, { recursive: true });
  for (const name of beside) {
    cpSync(join(EXAMPLES, name), join(parent, name), { recursive: true });
  }
  return directory;
}

/** A stand-in for the browser `ddd gui` opens: a program that writes the address it is opened
 * with to a file beside it, and a function answering that address once it is there. A shell
 * script, or on Windows a batch file. `webbrowser` splits `BROWSER` at `os.pathsep` - Node's
 * `path.delimiter`, `:` or on Windows `;` - and runs an entry with no `%s` in it whole, as one
 * program handed the address as its one argument (`GenericBrowser`): so the program's path may
 * hold no such separator. It may hold a space, though no CI run has had one, so a batch file
 * reached through such a path is untested. A batch file reads the address as `%*`, since cmd
 * splits `%1` at the `=` of `?code=`. */
function recorder(directory: string): { program: string; opened: () => Promise<string> } {
  mkdirSync(directory, { recursive: true });
  const file = join(directory, "opened.txt");
  const program = join(directory, process.platform === "win32" ? "record.cmd" : "record.sh");
  if (program.includes(delimiter)) {
    throw new Error(`webbrowser cannot run ${program}: it splits BROWSER at ${delimiter}`);
  }
  if (process.platform === "win32") {
    writeFileSync(program, '@echo off\r\n>"%~dp0opened.txt" echo %*\r\n');
  } else {
    writeFileSync(program, '#!/bin/sh\nprintf \'%s\' "$1" > "$(dirname "$0")/opened.txt"\n', {
      mode: 0o755,
    });
  }
  const opened = async () => {
    // `launched` runs on a thread of its own once the address is printed (server.py's `run`).
    await expect
      .poll(
        () => {
          try {
            return existsSync(file) && readFileSync(file, "utf8").trim() !== "";
          } catch {
            // Refused while the program still holds the file - EBUSY on Windows, say, while
            // cmd.exe holds its redirect: no answer yet, so asked again, never the poll's end.
            return false;
          }
        },
        {
          message: `the address ddd gui opened its browser on, written to ${file}`,
          timeout: 10_000,
        },
      )
      .toBe(true);
    return readFileSync(file, "utf8").trim();
  };
  return { program, opened };
}

/** `ddd gui` with the browser it opens itself, for the sign-in no other journey sees: every
 * other server is started with `--no-browser`. */
export type OpenedGui = Gui & { opened: () => Promise<string> };

/** What else `start` is told: `browser`, a program `ddd gui` opens its browser with, through the
 * `BROWSER` variable Python's `webbrowser` reads, in place of `--no-browser`. */
interface StartOptions {
  browser?: string;
}

/** How long `ddd gui` may take to print its address (`served`). A stock Windows, its virus
 * scanner reading each file python opens as it starts, is a supported place to run the journeys:
 * a minute, where a fixture's whole start, its first analysis included, takes under a third of a
 * second on the Linux development PC (measured), so that only a server that will not start waits
 * it out. */
const ADDRESS_WAIT_MS = 60_000;

/** How long the first analysis may take to land once the address is printed (`analysed`), on the
 * same slow machine: the generated project's 20,000 declarations are written, served and analysed
 * in about a second and a quarter on the Linux development PC (measured). Whatever of a journey
 * lasts until the first analysis of a project it opens is over is given as long, beside the
 * journey's minute as a start is (`untilFirstAnalysed`, `FIRST_ANALYSIS_MS`). */
export const ANALYSIS_WAIT_MS = 120_000;

/** How long the analysis a change asks for may take to land (`changedAndAnalysed`,
 * `caughtUpAfter`, and whatever else of a journey lasts until a change has been analysed): waits
 * within the journey's own minute, of which each takes half at most. */
export const CHANGE_ANALYSIS_WAIT_MS = 30_000;

/** How long a fixture may take to start `ddd gui` and to stop it (`start`, `stop`): its address
 * and its first analysis, with room for the copy made before it and for the stop. A fixture that
 * starts a server is given this time of its own (`test`), and `copiedGui` gives each start it
 * makes as much beside the journey's, so that a start too slow ends in the words of the wait it
 * outran rather than in the journey's timeout. */
const START_MS = ADDRESS_WAIT_MS + ANALYSIS_WAIT_MS + 20_000;

/** How long a wait for the first analysis of a project the journey opens is given beside the
 * journey's minute (`untilFirstAnalysed`): the time of that analysis, which the wait itself is
 * given, and the 20 s a start has beyond its waits, so that a wait begun in the last moments of
 * the journey's minute still ends in its own words, at its own time, before the journey's. A poll
 * stops a quarter of a second short of the test's own end (`deadlineForMatcher`, in Playwright),
 * so the margin has to be longer than that; the 20 s cost nothing, since the journey keeps only
 * what the wait took once it ends. */
const FIRST_ANALYSIS_MS = ANALYSIS_WAIT_MS + 20_000;

/** `ddd gui` over `directory`, already prepared, naming `project` on the command line or opening
 * on the start page where it is empty; stopped by the `Gui`'s own `stop`. The shared head of
 * `serving` and `copiedGui`. */
async function start(
  directory: string,
  project: readonly string[],
  options: StartOptions = {},
): Promise<Gui> {
  // python -m ddd rather than the ddd launcher: on Windows the launcher starts python as a child
  // of its own, which killing the launcher leaves running, holding the port and the copy.
  const child = spawn(
    process.env.DDD_PYTHON ?? "python",
    ["-m", "ddd", "gui", ...project, ...(options.browser === undefined ? ["--no-browser"] : [])],
    {
      cwd: directory,
      // Its stderr piped rather than inherited, and passed on line by line (`served`).
      stdio: ["ignore", "pipe", "pipe"],
      ...(options.browser === undefined
        ? {}
        : { env: { ...process.env, BROWSER: options.browser } }),
    },
  );
  let stopped = false;
  const stop = async () => {
    if (!stopped) {
      stopped = true;
      await terminated(child);
    }
  };
  try {
    const address = await served(child);
    // A journey changing a file "from outside" means a file the server has read. The address is
    // printed before the first analysis lands, and a file written in that moment is read by that
    // analysis or by the one after, as it happens: two drifts of one journey can be split between
    // them, its arrow then naming one disagreement where the journey made two.
    if (project.length > 0) await analysed(address, "its first analysis", ANALYSIS_WAIT_MS);
    return { address, directory, stop };
  } catch (error) {
    await stop();
    throw error;
  }
}

/** A test's time as `besideTheJourney` reads and sets it: the journey's own `TestInfo`, or a
 * stand-in for it. */
type Timed = Pick<TestInfo, "timeout" | "setTimeout">;

/** The waits `besideTheJourney` has in flight, by the test that makes them: how many still run,
 * the time they were given together, and when the first of them began. */
const inFlight = new WeakMap<Timed, { waits: number; given: number; begun: number }>();

/** What `waiting` answers, its time not taken from the journey's. The test is given `more`
 * milliseconds more as the wait begins, and nothing is taken back while any wait given time so
 * still runs: one begun past the journey's own time, in the time another was given, keeps all of
 * its own as that other ends. As the last of those in flight ends, what they were all given is
 * taken back, and the test is given what passed since the first of them began: the time they took
 * together, once, however many overlapped. So a start `copiedGui` makes in the midst of a journey,
 * too slow, ends in the words of the wait it outran, as a start a fixture makes does, and so does a
 * wait for the first analysis of a project the journey opens (`untilFirstAnalysed`); either way,
 * what was left of the journey's own time is left still. Nothing is changed for a test with no
 * timeout. */
export async function besideTheJourney<T>(
  testInfo: Timed,
  more: number,
  waiting: () => Promise<T>,
): Promise<T> {
  if (testInfo.timeout === 0) return waiting();
  let flight = inFlight.get(testInfo);
  if (flight === undefined || flight.waits === 0) {
    flight = { waits: 0, given: 0, begun: Date.now() };
    inFlight.set(testInfo, flight);
  }
  flight.waits += 1;
  flight.given += more;
  testInfo.setTimeout(testInfo.timeout + more);
  try {
    return await waiting();
  } finally {
    flight.waits -= 1;
    if (flight.waits === 0) {
      const together = Date.now() - flight.begun;
      testInfo.setTimeout(testInfo.timeout - flight.given + together);
    }
  }
}

/** What `waiting` answers: a wait of the journey's own that lasts until the first analysis of a
 * project the journey opens is over, which no fixture waits for, given `FIRST_ANALYSIS_MS` beside
 * the journey's minute as a start is given its time (`besideTheJourney`). The wait is given
 * `ANALYSIS_WAIT_MS` where it is made, 20 s less, so that a first analysis too slow fails the
 * journey with that wait's own error rather than the journey's timeout, however late in the
 * journey's minute the wait began. */
export function untilFirstAnalysed<T>(waiting: () => Promise<T>): Promise<T> {
  return besideTheJourney(base.info(), FIRST_ANALYSIS_MS, waiting);
}

/** `ddd gui` over `directory`, handed to `use` and stopped after it whatever it did. */
async function serving(
  directory: string,
  project: readonly string[],
  use: (gui: Gui) => Promise<void>,
): Promise<void> {
  const gui = await start(directory, project);
  try {
    await use(gui);
  } finally {
    await gui.stop();
  }
}

/** `ddd gui` over a fresh copy of an example, with its project named or not. */
async function started(
  example: Example,
  named: boolean,
  use: (gui: Gui) => Promise<void>,
  testInfo: TestInfo,
): Promise<void> {
  // Under test-results/, which Playwright empties at the start of every run: a failed journey
  // then keeps its copy beside its trace, and nothing here has to remove it.
  const directory = testInfo.outputPath(example.directory);
  cpSync(join(EXAMPLES, example.directory), directory, { recursive: true });
  await serving(directory, named ? [join(directory, example.project)] : [], use);
}

/** What a wait for an analysis reads of the state the page follows, `/api/state`. */
interface Followed {
  version: number;
  revision: number;
  analysing: boolean;
  /** Why the last analysis to end raised, until one finishes; `null` where it finished. */
  failed: string | null;
}

/**
 * Whether `state` holds a later revision than `past`, with no analysis under way.
 *
 * Past every analysis, and not the one revision alone: a file with no stamp before an analysis
 * reads it has the revision published asking for another (`_finished`, session.py), which lands a
 * moment later. Opening examples/demo makes two so, for its sub-project's own
 * event_logger.ddd.json.
 */
function landed(state: Followed, past: number): boolean {
  return state.revision > past && !state.analysing;
}

/**
 * The error a wait for an analysis ends in once its time is up: what `ddd gui` at `address` had not
 * done, and what the last state it answered said, which tells three causes apart. An analysis
 * still under way is a machine too slow for the wait; none, a change the server never saw; and one
 * that raised has left why in `failed`. Where the wait is on the page, that state is the last the
 * page was answered: the server may be past it, and the page not told.
 */
function gaveUp(address: string, undone: string, last: Followed | null, within: number): Error {
  const said =
    last === null
      ? "it answered no state"
      : `the last state it answered said revision ${last.revision}, ` +
        `with ${last.analysing ? "an" : "no"} analysis under way` +
        (last.failed === null ? "" : `; the last to end had failed: ${last.failed}`);
  return new Error(
    `ddd gui at ${new URL(address).origin} had not ${undone} ` +
      `within ${within / 1000} s: ${said}`,
  );
}

/**
 * Resolves with the server's state once its newest revision is past `past` and no analysis is
 * under way (`landed`); a server that has not got there within `within` milliseconds fails the
 * journey, saying that `awaited` had not finished. Asked of the state the page itself follows,
 * signed in with the address's own token, and never of anything a journey reads.
 */
export async function analysed(
  address: string,
  awaited: string,
  within: number,
  past = 0,
): Promise<Followed> {
  // The token the printed address carries, sent as the page sends it, in the `authorization`
  // header: ddd gui sets no cookie.
  const token = new URL(address).searchParams.get("token");
  if (token === null) throw new Error(`ddd gui printed an address with no token: ${address}`);
  const headers = { authorization: `Bearer ${token}` };
  // Bounded, as `served` is, so that an analysis that never lands fails the journey saying so.
  const deadline = Date.now() + within;
  let last: Followed | null = null;
  for (;;) {
    const after = last === null ? "" : `?after=${last.version}`;
    const asked = new URL(`/api/state${after}`, address);
    const signal = AbortSignal.timeout(Math.max(deadline - Date.now(), 0));
    try {
      const response = await fetch(asked, { headers, signal });
      // Refused - signed out, or no project open - it would be refused again at every ask, and
      // the journey would wait out its own timeout saying nothing of why.
      if (response.status !== 200) {
        throw new Error(
          `ddd gui answered ${response.status} to ${asked.pathname}: ${await response.text()}`,
        );
      }
      last = (await response.json()) as Followed;
    } catch (error) {
      if (!(error instanceof DOMException && error.name === "TimeoutError")) throw error;
      throw gaveUp(address, `finished ${awaited}`, last, within);
    }
    if (landed(last, past)) return last;
  }
}

/**
 * Makes `change`, a change to the files of the project `gui` serves, and resolves with what it
 * answers once the server has read it: a later revision has landed and no analysis is under way.
 *
 * For a journey that makes its change before it opens the page, and then presses what a revision
 * takes away. The server looks at its files once a second, so it sees a change up to a second
 * after it is made, and the revision that reads it lands in the midst of a journey that opened its
 * page at once. The page then asks again for what hangs on a revision, and withdraws, disables or
 * moves meanwhile what it offers: a press that is down on an Apply as it goes comes up on nothing,
 * and applies nothing.
 *
 * Not for a change the server does not look at, which no revision follows and which would have this
 * wait until it gave up: bytes written under a file's old stamp (`writeUnseen`), or a file that no
 * description names, such as a baseline. And not enough once the page is open, which draws a
 * revision a moment after the server has it (`caughtUpAfter`).
 */
export async function changedAndAnalysed<T>(gui: Gui, change: () => T | Promise<T>): Promise<T> {
  // Finished first: a revision still on its way may have read the files before the change.
  const under = "the analysis under way";
  const { revision } = await analysed(gui.address, under, CHANGE_ANALYSIS_WAIT_MS);
  const answer = await change();
  await analysed(gui.address, "the analysis of a change", CHANGE_ANALYSIS_WAIT_MS, revision);
  return answer;
}

/**
 * Does `act` while `page` is open, and resolves with what it answers once the page has drawn the
 * revision that follows: a later one than the server had before, with no analysis under way.
 *
 * For a journey that presses next what a revision takes away (`changedAndAnalysed`): after a save
 * from outside, an Apply of the page's own, or one refused as stale, for which the server reads
 * the files again. What a tab lists need not say that the page is there. Most lists are asked for
 * again as soon as a write is answered, and the server answers from the newest revision it has: a
 * row can show what an analysis read while the page still holds the revision before it.
 *
 * A new revision has the page ask questions of its own, for a plan or a list, and those need not be
 * answered yet: a journey that goes on to something drawn from such an answer waits for it there.
 */
export async function caughtUpAfter<T>(
  page: Page,
  gui: Gui,
  act: () => T | Promise<T>,
): Promise<T> {
  let last = await analysed(gui.address, "the analysis under way", CHANGE_ANALYSIS_WAIT_MS);
  const { revision } = last;
  const told = page.waitForResponse(
    async (response) => {
      if (new URL(response.url()).pathname !== "/api/state" || !response.ok()) return false;
      last = (await response.json()) as Followed;
      return landed(last, revision);
    },
    { timeout: CHANGE_ANALYSIS_WAIT_MS },
  );
  // An `act` that fails ends the journey with its own error alone: the wait it leaves behind ends
  // in one too, which would stand beside it.
  told.catch(() => undefined);
  const answer = await act();
  await told.catch((error) => {
    if (!(error instanceof errors.TimeoutError)) throw error;
    const undone = "told the page that it had finished the analysis of a change";
    throw gaveUp(gui.address, undone, last, CHANGE_ANALYSIS_WAIT_MS);
  });
  // The page's own request for the state has had its answer: a later revision, with no analysis
  // under way. The two frames give what the page does with that answer, the render among it, the
  // time to run before the journey looks. No journey shows them needed: those of helpers.spec.ts
  // that look at the page at once after this pass without them.
  await twoFrames(page);
  return answer;
}

/**
 * The address `ddd gui` prints on its stdout once it serves (pytest pins the stream). Its stderr is
 * read too, each line passed on as it was when stderr was inherited, so that an address that never
 * comes is an error naming what each stream gave, rather than a journey waiting out its timeout and
 * its teardown another. `run` (server.py) takes its stdout before any plugin's hook runs, and
 * prints the address there: a hook binds stdout to stderr for the whole process while it runs.
 */
function served(child: ChildProcess): Promise<string> {
  return new Promise((resolve, reject) => {
    if (child.stdout === null || child.stderr === null) {
      reject(new Error("ddd gui has no stdout or no stderr to read"));
      return;
    }
    const streams = { stdout: child.stdout, stderr: child.stderr };
    const seen: Record<"stdout" | "stderr", string[]> = { stdout: [], stderr: [] };
    let waiting = true;
    const settle = (settled: () => void) => {
      if (!waiting) return;
      waiting = false;
      clearTimeout(timer);
      settled();
    };
    const timer = setTimeout(() => {
      settle(() =>
        reject(
          new Error(
            `ddd gui (pid ${child.pid}) printed no address within ${ADDRESS_WAIT_MS / 1000} s: ` +
              `its stdout gave ${JSON.stringify(seen.stdout)}, ` +
              `its stderr ${JSON.stringify(seen.stderr)}`,
          ),
        ),
      );
    }, ADDRESS_WAIT_MS);
    for (const name of ["stdout", "stderr"] as const) {
      createInterface({ input: streams[name] }).on("line", (line) => {
        if (waiting) seen[name].push(line);
        if (name === "stderr") {
          process.stderr.write(`${line}\n`);
          return;
        }
        const address = /serving (\S+)/.exec(line)?.[1];
        if (address !== undefined) settle(() => resolve(address));
      });
    }
    child.once("exit", (code) =>
      settle(() => reject(new Error(`ddd gui exited with ${code} before serving`))),
    );
  });
}

function terminated(child: ChildProcess): Promise<void> {
  return new Promise((resolve) => {
    if (child.exitCode !== null || child.signalCode !== null) {
      resolve();
      return;
    }
    child.once("exit", () => resolve());
    child.kill();
  });
}

/** How the machine's sockets stand, by Windows' own programs: the ports the system gives out, the
 * ranges it keeps back, and every socket with its state, with `-q` those too that hold a port and
 * have not connected, which count among the ports given out. Each in the words the program wrote,
 * whose language is the system's, under a line saying how it ended and how many lines it wrote: one
 * that is not there, fails, or takes more than ten seconds says so there. */
export function socketsTold(): [command: string, told: string][] {
  return [
    "netsh interface ipv4 show dynamicport tcp",
    "netsh interface ipv4 show excludedportrange protocol=tcp",
    "netstat -anoq",
  ].map((command) => {
    const [program = "", ...options] = command.split(" ");
    // Unless told, no more than a megabyte is taken: the sockets of a machine out of ports are more.
    const bounds = { encoding: "utf8", timeout: 10_000, maxBuffer: 2 ** 25 } as const;
    const { error, status, stdout, stderr } = spawnSync(program, options, bounds);
    const said = `${stdout ?? ""}${stderr ?? ""}`;
    const ended = error?.message ?? `ended with ${status}`;
    return [command, `${ended}, ${said.split("\n").length - 1} lines\n${said}`];
  });
}

export const test = base.extend<{
  socketsAttached: undefined;
  gui: Gui;
  bareGui: Gui;
  vocabularyGui: Gui;
  structuresGui: Gui;
  generatedGui: Gui;
  chainedGui: Gui;
  mappedGui: Gui;
  copiedGui: CopiedGui;
  openedGui: OpenedGui;
}>({
  // How the machine's sockets stand, attached to the result of a journey that fails because the
  // system had no buffer space for a connection of the browser's (`net::ERR_NO_BUFFER_SPACE`).
  socketsAttached: [
    // biome-ignore lint/correctness/noEmptyPattern: Playwright reads a fixture's dependencies from this pattern
    async ({}, use, testInfo) => {
      await use(undefined);
      if (!testInfo.errors.some(({ message }) => message?.includes("ERR_NO_BUFFER_SPACE"))) return;
      for (const [command, told] of socketsTold()) await testInfo.attach(command, { body: told });
    },
    { auto: true },
  ],
  gui: [
    // biome-ignore lint/correctness/noEmptyPattern: Playwright reads a fixture's dependencies from this pattern
    async ({}, use, testInfo) => started(DEMO, true, use, testInfo),
    { timeout: START_MS },
  ],
  bareGui: [
    // biome-ignore lint/correctness/noEmptyPattern: Playwright reads a fixture's dependencies from this pattern
    async ({}, use, testInfo) => started(DEMO, false, use, testInfo),
    { timeout: START_MS },
  ],
  vocabularyGui: [
    // biome-ignore lint/correctness/noEmptyPattern: Playwright reads a fixture's dependencies from this pattern
    async ({}, use, testInfo) => started(VOCABULARY, true, use, testInfo),
    { timeout: START_MS },
  ],
  structuresGui: [
    // biome-ignore lint/correctness/noEmptyPattern: Playwright reads a fixture's dependencies from this pattern
    async ({}, use, testInfo) => started(STRUCTURES, true, use, testInfo),
    { timeout: START_MS },
  ],
  generatedGui: [
    // biome-ignore lint/correctness/noEmptyPattern: Playwright reads a fixture's dependencies from this pattern
    async ({}, use, testInfo) => {
      const directory = testInfo.outputPath("generated");
      generated(directory);
      await serving(directory, [join(directory, "project.ddd.json")], use);
    },
    { timeout: GENERATE_WAIT_MS + START_MS },
  ],
  chainedGui: [
    // biome-ignore lint/correctness/noEmptyPattern: Playwright reads a fixture's dependencies from this pattern
    async ({}, use, testInfo) => {
      const directory = testInfo.outputPath("chained");
      generated(directory, CHAIN);
      await serving(directory, [join(directory, "project.ddd.json")], use);
    },
    { timeout: GENERATE_WAIT_MS + START_MS },
  ],
  mappedGui: [
    // biome-ignore lint/correctness/noEmptyPattern: Playwright reads a fixture's dependencies from this pattern
    async ({}, use, testInfo) => {
      const drive = process.env.DDD_MAPPED_DRIVE;
      if (drive === undefined) {
        throw new Error("mappedGui serves a mapped drive, which DDD_MAPPED_DRIVE must name");
      }
      // A directory of the test's own on the drive, as `started` makes one under test-results -
      // but a fresh one each run: nothing empties the drive as Playwright empties test-results, and
      // the test's id is the same from one run to the next, so a run by hand on a drive kept
      // would otherwise find the file an earlier run created there.
      const directory = join(
        mkdtempSync(join(`${drive}\\`, `ddd-${testInfo.testId}-`)),
        DEMO.directory,
      );
      cpSync(join(EXAMPLES, DEMO.directory), directory, { recursive: true });
      await serving(directory, [join(directory, DEMO.project)], use);
    },
    { timeout: START_MS },
  ],
  openedGui: [
    // biome-ignore lint/correctness/noEmptyPattern: Playwright reads a fixture's dependencies from this pattern
    async ({}, use, testInfo) => {
      const directory = testInfo.outputPath(DEMO.directory);
      cpSync(join(EXAMPLES, DEMO.directory), directory, { recursive: true });
      const browser = recorder(testInfo.outputPath("browser"));
      const gui = await start(directory, [join(directory, DEMO.project)], {
        browser: browser.program,
      });
      try {
        await use({ ...gui, opened: browser.opened });
      } finally {
        await gui.stop();
      }
    },
    { timeout: START_MS },
  ],
  // biome-ignore lint/correctness/noEmptyPattern: Playwright reads a fixture's dependencies from this pattern
  copiedGui: async ({}, use, testInfo) => {
    // Every start, kept as it begins: one still starting when the test ends is stopped too.
    const starts: Promise<Gui>[] = [];
    let copies = 0;
    let ended = false;
    try {
      await use(async (name, change, options) => {
        const example = EXAMPLES_BY_NAME[name];
        // Numbered before anything is awaited, so two calls in flight never share a directory.
        const numbered = testInfo.outputPath(`${example.directory}-${copies}`);
        copies += 1;
        const directory = copiedExample(example, numbered);
        await change(directory);
        // A change still running when the test ended starts nothing: nothing would stop it.
        if (ended) throw new Error(`the test ended before ${directory} was served`);
        const named = options?.named ?? true;
        const begun = besideTheJourney(testInfo, START_MS, () =>
          start(directory, named ? [join(directory, example.project)] : []),
        );
        starts.push(begun);
        return begun;
      });
    } finally {
      ended = true;
      // `start` stops a server whose start fails; every one that started is stopped here.
      for (const outcome of await Promise.allSettled(starts)) {
        if (outcome.status === "fulfilled") await outcome.value.stop();
      }
    }
  },
});

export { expect } from "@playwright/test";
