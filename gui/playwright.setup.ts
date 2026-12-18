import { existsSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

/** The files the build reads beside `src` and `public`, under the page's own directory: the entry,
 * the manifest and the lock file npm installs from, the configurations of the compiler and of
 * Vite, and the walk that writes the licences beside the pages (`npm run build`). */
const READ = [
  "index.html",
  "package.json",
  "package-lock.json",
  "tsconfig.json",
  "vite.config.ts",
  "scripts/licenses.mjs",
] as const;

/** The directories `unbuilt` weighs whole, every file under them but those of `src` no build opens
 * (`unread`): `src`, whose modules the build bundles from `main.tsx`, and `public`, which it copies
 * beside the pages as it is. */
const READ_WHOLE = ["src", "public"] as const;

/** Whether `path`, from the page's directory with `/`, is a file of `src` that no build opens: a
 * test of Vitest's, a story, the sample answers the stories draw from, a declaration file, and the
 * types `npm run schemas` writes into `src/generated/`, anew at each run, which the page reaches
 * through `export type *` alone (`src/api/types.ts`). `src/layers.test.ts` holds the page to
 * importing none of the first three. */
function unread(path: string): boolean {
  return (
    /\.test\.tsx?$/.test(path) ||
    /\.stories\.tsx$/.test(path) ||
    path.startsWith("src/stories/") ||
    path.startsWith("src/generated/") ||
    path.endsWith(".d.ts")
  );
}

/** Every file under `directory` of `root`, by its path from `root` with `/`; none where it is not
 * there. */
function filesUnder(root: string, directory: string): string[] {
  const top = join(root, directory);
  if (!existsSync(top)) return [];
  return readdirSync(top, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => relative(root, join(entry.parentPath, entry.name)).replaceAll("\\", "/"));
}

/** When `path` was last written, in nanoseconds; `null` where it is not there. */
function written(path: string): bigint | null {
  return statSync(path, { bigint: true, throwIfNoEntry: false })?.mtimeNs ?? null;
}

/**
 * Why the journeys cannot drive the compiled pages in `pages` as built from the page's sources in
 * `gui`, in a sentence; `undefined` where they can. A journey drives the last build, not the
 * sources, so pages older than a file of their sources (`READ`, `READ_WHOLE`) may be those of an
 * earlier state of them. Not every file weighed is one a build reads - a module only the tests
 * import, or `src/api/types.ts`, which re-exports types alone - and a refusal for one costs a build
 * that gives the same pages, where a pass would have the journeys drive older ones. The pages are
 * as old as their `index.html`, which every build writes, as `npm run watch` does at each change it
 * rebuilds on, and a source as old as when it was last written: a checkout writes its files before
 * a build reads them, and a build reads them before it writes the pages. So a source dated at the
 * very instant of the pages stops nothing: the clock that dates a file can give two writes one
 * time, as it gives a build's own `index.html` and the last of its assets. A file of `src` that no
 * build opens stops nothing (`unread`), and neither does a source deleted with nothing else
 * changed, which leaves no time to compare.
 */
export function unbuilt(gui: string, pages: string): string | undefined {
  const shown = relative(gui, pages).replaceAll("\\", "/");
  const built = written(join(pages, "index.html"));
  if (built === null) {
    return `There are no compiled pages in ${shown} for the journeys to drive: run npm run build.`;
  }
  const whole = READ_WHOLE.flatMap((directory) => filesUnder(gui, directory));
  const sources = [...READ, ...whole.filter((path) => !unread(path))];
  let newest: { path: string; time: bigint } | undefined;
  for (const path of sources) {
    const time = written(join(gui, path));
    if (time !== null && (newest === undefined || time > newest.time)) newest = { path, time };
  }
  if (newest === undefined || newest.time <= built) return undefined;
  return (
    `A file of the sources of the compiled pages in ${shown}, ${newest.path}, was written after ` +
    `them, and the journeys drive the pages, not their sources: run npm run build.`
  );
}

/** Stops a run of the journeys, before any of them, over pages older than a file of their sources
 * (`unbuilt`). Builds nothing: a build is the reader's to start. */
export default function refuseUnbuiltPages(): void {
  const gui = fileURLToPath(new URL(".", import.meta.url));
  const why = unbuilt(gui, join(gui, "..", "src", "ddd", "gui", "static"));
  if (why !== undefined) throw new Error(why);
}
