import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, describe, expect, test } from "vitest";

/*
 * The layers of the page, and the direction its imports may take between them.
 *
 * A folder imports the folders before it in this list, and no folder after it: what is generated
 * from the contract; the calls to the server; the logic, pure; the stores that hold what the page
 * remembers; the controls that know no screen's business; the views a screen draws with; the
 * screens; the hooks and the root that join them; and `main.tsx`, which mounts the root. `ui`
 * imports no folder of the page at all: a control is the part of a screen that could be lifted out
 * of it.
 *
 * Every source file has a place. A folder that is not in the list fails the walk until it is put
 * there, so a new folder chooses its layer the way a new module of `ddd` does (`test_layers.py`).
 * Three kinds of file are left out of the direction, as importers: a test, a story (`*.stories.tsx`
 * and `stories/`, the fixtures the stories and the tests draw from) and `vite-env.d.ts`. Each is
 * read by a tool, never imported by the page, and says nothing of how the page is layered - a test
 * of a view reaches for the controls and the fixtures it needs. That none of them is imported by
 * the page is held below, so that the exemption stays one. `styles/` holds only css, which is no
 * source file and so needs no place: an import of a stylesheet (or any other asset) is not walked.
 * A worker's `new URL("./x.ts", import.meta.url)` is walked as the import it is, since Vite bundles
 * the file it names as a module of the page.
 */
const LAYERS = [
  "generated",
  "api",
  "lib",
  "state",
  "ui",
  "components",
  "screens",
  "app",
  "main.tsx",
] as const;

/** Where a file is in the layers, by the folder it sits in or, for the root, by its own name. */
function layerOf(file: string): string | null {
  const first = file.split("/")[0] as string;
  return (LAYERS as readonly string[]).includes(first) ? first : null;
}

/** A file read by a tool and never imported by the page (see the first comment). */
function leftOut(file: string): boolean {
  return /\.test\.tsx?$/.test(file) || /\.stories\.tsx$/.test(file) || /^stories\//.test(file);
}

const SOURCE = /\.tsx?$/;
const ASSET = /\.(css|svg|png|json)$/;

/** Every source file under `root`, as the path from it with `/`, sorted. */
function sourceFiles(root: string, at = ""): string[] {
  const found: string[] = [];
  for (const entry of readdirSync(join(root, at), { withFileTypes: true })) {
    const path = at === "" ? entry.name : `${at}/${entry.name}`;
    if (entry.isDirectory()) found.push(...sourceFiles(root, path));
    else if (SOURCE.test(entry.name)) found.push(path);
  }
  return found.sort();
}

/** The relative specifiers a file imports: a static import, type-only or not, a side-effect import,
 * a re-export with a source, a dynamic `import()`, and a `new URL("./x", import.meta.url)`, which
 * is how a worker or an asset is named, and which the bundler follows to the file. */
function specifiersOf(text: string): string[] {
  const found: string[] = [];
  const static_ = /^[ \t]*(?:import|export)\s+(?:type\s+)?(?:[^'";]*?\sfrom\s+)?["']([^"']+)["']/gm;
  const dynamic = /\bimport\(\s*["']([^"']+)["']\s*\)/g;
  const located = /\bnew\s+URL\(\s*["']([^"']+)["']\s*,\s*import\.meta\.url\s*\)/g;
  for (const pattern of [static_, dynamic, located]) {
    for (const match of text.matchAll(pattern)) found.push(match[1] as string);
  }
  return found.filter((specifier) => specifier.startsWith("."));
}

type Edge = readonly [from: string, to: string];

/** Where an import of `specifier` made in `from` lands among `files`, or `null` for an asset. A
 * relative import that names no file of the tree throws: it would go unwalked. */
function resolved(from: string, specifier: string, files: ReadonlySet<string>): string | null {
  if (ASSET.test(specifier)) return null;
  const base = join(dirname(from), specifier).split("\\").join("/");
  const hit = [base, `${base}.ts`, `${base}.tsx`, `${base}/index.ts`, `${base}/index.tsx`].find(
    (candidate) => files.has(candidate),
  );
  if (hit === undefined) throw new Error(`${from} imports '${specifier}', which is no file here`);
  return hit;
}

/** Every import of a file of the page, in file order: those of a test, a story or a fixture are not
 * read, being no part of what is layered (and this file spells imports in its own text). */
function edgesOf(root: string): Edge[] {
  const files = new Set(sourceFiles(root));
  const edges: Edge[] = [];
  for (const file of files) {
    if (leftOut(file)) continue;
    const text = readFileSync(join(root, file), "utf8");
    for (const specifier of specifiersOf(text)) {
      const to = resolved(file, specifier, files);
      if (to !== null) edges.push([file, to]);
    }
  }
  return edges;
}

/** What is wrong with the tree's layering: each file without a place, and each import that goes
 * from a layer to one after it, or from `ui` to any other folder, as `from -> to`. Sorted. */
function faults(root: string): { placeless: string[]; wrong: string[] } {
  const placeless = sourceFiles(root).filter(
    (file) => !leftOut(file) && file !== "vite-env.d.ts" && layerOf(file) === null,
  );
  const wrong: string[] = [];
  for (const [from, to] of edgesOf(root)) {
    if (leftOut(from)) continue;
    const here = layerOf(from);
    const there = layerOf(to);
    if (here === null || here === there) continue;
    const after = there === null || LAYERS.indexOf(there as never) > LAYERS.indexOf(here as never);
    if (after || here === "ui") wrong.push(`${from} -> ${to}`);
  }
  return { placeless, wrong: [...new Set(wrong)].sort() };
}

/** The files of the page that import each other round a loop, each loop as its files sorted, by
 * Tarjan's strongly connected components over the page's own files (tests and stories left out). */
function cyclesOf(root: string): string[][] {
  const graph = new Map<string, string[]>();
  for (const [from, to] of edgesOf(root)) {
    if (leftOut(from) || leftOut(to)) continue;
    graph.set(from, [...(graph.get(from) ?? []), to]);
  }
  const index = new Map<string, number>();
  const low = new Map<string, number>();
  const open: string[] = [];
  const cycles: string[][] = [];
  const visit = (node: string): void => {
    index.set(node, index.size);
    low.set(node, index.get(node) as number);
    open.push(node);
    for (const next of graph.get(node) ?? []) {
      if (!index.has(next)) {
        visit(next);
        low.set(node, Math.min(low.get(node) as number, low.get(next) as number));
      } else if (open.includes(next)) {
        low.set(node, Math.min(low.get(node) as number, index.get(next) as number));
      }
    }
    if (low.get(node) === index.get(node)) {
      const members = open.splice(open.indexOf(node));
      if (members.length > 1) cycles.push(members.sort());
    }
  };
  for (const node of [...graph.keys()].sort()) if (!index.has(node)) visit(node);
  return cycles.sort();
}

const SRC = dirname(fileURLToPath(import.meta.url));

/*
 * Today's imports that go the wrong way, as data. The list only shrinks: a pair that is not here
 * fails the walk, and so does a pair that is here and no longer exists, so a move takes its entries
 * off in the commit that makes it.
 */
const WRONG_WAY: readonly string[] = [
  "api/client.ts -> lib/announcing.ts",
  "api/client.ts -> state/edits.ts",
  "components/UnitPanelView.tsx -> app/useDrawnRows.ts",
  "components/ValuesGridView.tsx -> app/focus.ts",
  "screens/ComponentPage.tsx -> app/updating.ts",
  "screens/ComponentPage.tsx -> app/useDrawnRows.ts",
  "screens/ComponentPage.tsx -> app/useKept.ts",
  "screens/ComponentPage.tsx -> app/useWritten.ts",
  "screens/ConstantPanel.tsx -> app/updating.ts",
  "screens/ConstantPanel.tsx -> app/useDebounced.ts",
  "screens/DeclarePanel.tsx -> app/useDebounced.ts",
  "screens/FilesPage.tsx -> app/useDebounced.ts",
  "screens/FilesPage.tsx -> app/useKept.ts",
  "screens/FindingsPage.tsx -> app/updating.ts",
  "screens/FindingsPage.tsx -> app/useDebounced.ts",
  "screens/GoTo.tsx -> app/useDebounced.ts",
  "screens/GraphPage.tsx -> app/useKept.ts",
  "screens/GraphPage.tsx -> app/useLayout.ts",
  "screens/GraphPage.tsx -> app/useReducedMotion.ts",
  "screens/ProjectPage.tsx -> app/updating.ts",
  "screens/ProjectPage.tsx -> app/useDrawnRows.ts",
  "screens/RasterPanel.tsx -> app/updating.ts",
  "screens/RasterPanel.tsx -> app/useDebounced.ts",
  "screens/SectionPanel.tsx -> app/updating.ts",
  "screens/SectionPanel.tsx -> app/useDebounced.ts",
  "screens/SharedPage.tsx -> app/useDebounced.ts",
  "screens/SharedPage.tsx -> app/useKept.ts",
  "screens/TypePanel.tsx -> app/updating.ts",
  "screens/TypePanel.tsx -> app/useDebounced.ts",
  "screens/TypesPage.tsx -> app/useKept.ts",
  "screens/UnitPanel.tsx -> app/updating.ts",
  "screens/UnitPanel.tsx -> app/useDebounced.ts",
  "screens/UnitsPage.tsx -> app/useKept.ts",
  "screens/ValuesPage.tsx -> app/updating.ts",
  "screens/ValuesPage.tsx -> app/useDebounced.ts",
  "screens/ValuesPage.tsx -> app/useKept.ts",
  "screens/ValuesPage.tsx -> app/useWritten.ts",
  "screens/VariablePanel.tsx -> app/updating.ts",
  "screens/VariablePanel.tsx -> app/useDebounced.ts",
  "ui/ComboBox.tsx -> lib/typing.ts",
  "ui/PageHeading.tsx -> app/focus.ts",
  "ui/Panel.tsx -> app/focus.ts",
  "ui/Sentence.tsx -> lib/route.ts",
  "ui/Sentence.tsx -> lib/unloaded.ts",
  "ui/Table.tsx -> lib/findingsWindow.ts",
  "ui/Table.tsx -> lib/pressing.ts",
  "ui/UpdatingNote.tsx -> lib/announcing.ts",
];

/** The one loop of files today, inside `lib/`: the layout takes a constant from its answers' module,
 * and that module names the layout's `Placed` type. Erase the types and the loop closes no more.
 * It sits within one folder, so the direction does not see it. */
const LOOPS: readonly (readonly string[])[] = [["lib/layout.ts", "lib/layoutAnswers.ts"]];

describe("the page's imports go one way", () => {
  const found = faults(SRC);

  test("every source file has a place", () => {
    expect(found.placeless).toEqual([]);
  });

  test("an import that goes the wrong way is listed, and a listed one still exists", () => {
    const listed = new Set(WRONG_WAY);
    const unlisted = found.wrong.filter((pair) => !listed.has(pair));
    const gone = WRONG_WAY.filter((pair) => !found.wrong.includes(pair));
    expect({ unlisted, gone }).toEqual({ unlisted: [], gone: [] });
  });

  test("the files that import each other round a loop are the listed ones", () => {
    expect(cyclesOf(SRC)).toEqual(LOOPS.map((loop) => [...loop]));
  });

  test("no file of the page imports a test, a story or a fixture", () => {
    const reached = edgesOf(SRC)
      .filter(([from, to]) => !leftOut(from) && leftOut(to))
      .map(([from, to]) => `${from} -> ${to}`);
    expect(reached).toEqual([]);
  });
});

describe("the walk itself", () => {
  const made: string[] = [];
  afterAll(() => {
    for (const path of made) rmSync(path, { recursive: true, force: true });
  });

  /** A tree of `files` (path to text) in a directory of its own. */
  function tree(files: Record<string, string>): string {
    const root = mkdtempSync(join(tmpdir(), "ddd-layers-"));
    made.push(root);
    for (const [path, text] of Object.entries(files)) {
      mkdirSync(dirname(join(root, path)), { recursive: true });
      writeFileSync(join(root, path), text);
    }
    return root;
  }

  test("an import of a later layer is wrong, in each of the forms an import takes", () => {
    const root = tree({
      "lib/a.ts": 'import { b } from "../screens/b";\nimport type { c } from "../app/c";\n',
      "lib/d.ts": 'export { e } from "../screens/e";\nexport type * from "../app/c";\n',
      "lib/f.ts": 'const g = () => import("../screens/b");\nimport "../screens/e";\n',
      "lib/h.ts": 'import {\n  x,\n  y,\n} from "../screens/b";\n',
      "screens/b.tsx": "export const b = 1;\n",
      "screens/e.tsx": "export const e = 1;\n",
      "app/c.ts": "export type c = 1;\n",
    });
    expect(faults(root).wrong).toEqual([
      "lib/a.ts -> app/c.ts",
      "lib/a.ts -> screens/b.tsx",
      "lib/d.ts -> app/c.ts",
      "lib/d.ts -> screens/e.tsx",
      "lib/f.ts -> screens/b.tsx",
      "lib/f.ts -> screens/e.tsx",
      "lib/h.ts -> screens/b.tsx",
    ]);
  });

  test("a worker's url is read as an import of the file it names", () => {
    const root = tree({
      "lib/a.ts": 'export const w = new Worker(new URL("../app/w.ts", import.meta.url), {});\n',
      "lib/b.ts": 'const icon = new URL("./icon.svg", import.meta.url);\n',
      "app/w.ts": "export const w = 1;\n",
    });
    expect(faults(root).wrong).toEqual(["lib/a.ts -> app/w.ts"]);
  });

  test("an import of an earlier layer is right, and so is one of its own folder", () => {
    const root = tree({
      "screens/a.tsx": 'import { b } from "../lib/b";\nimport { c } from "./c";\n',
      "screens/c.tsx": "export const c = 1;\n",
      "lib/b.ts": "export const b = 1;\n",
      "main.tsx": 'import "./app/app.css";\nimport { a } from "./screens/a";\n',
    });
    expect(faults(root)).toEqual({ placeless: [], wrong: [] });
  });

  test("ui imports no folder of the page, an earlier one included", () => {
    const root = tree({
      "ui/a.tsx": 'import { b } from "../lib/b";\nimport { g } from "../generated/g";\n',
      "lib/b.ts": "export const b = 1;\n",
      "generated/g.ts": "export type g = 1;\n",
    });
    expect(faults(root).wrong).toEqual(["ui/a.tsx -> generated/g.ts", "ui/a.tsx -> lib/b.ts"]);
  });

  test("a folder the layers do not name has no place", () => {
    const root = tree({
      "hooks/a.ts": "export const a = 1;\n",
      "stray.ts": "export const s = 1;\n",
    });
    expect(faults(root).placeless).toEqual(["hooks/a.ts", "stray.ts"]);
  });

  test("a test, a story and the fixtures are left out of the direction", () => {
    const root = tree({
      "lib/a.test.ts": 'import { v } from "../screens/v";\n',
      "ui/b.stories.tsx": 'import { v } from "../screens/v";\n',
      "stories/fixtures.ts": 'import { v } from "../screens/v";\n',
      "vite-env.d.ts": "declare const x: number;\n",
      "screens/v.tsx": "export const v = 1;\n",
    });
    expect(faults(root)).toEqual({ placeless: [], wrong: [] });
  });

  test("an import of a test or a story from the page is found", () => {
    const root = tree({
      "lib/a.ts": 'import { f } from "../stories/fixtures";\n',
      "stories/fixtures.ts": "export const f = 1;\n",
    });
    const reached = edgesOf(root).filter(([from, to]) => !leftOut(from) && leftOut(to));
    expect(reached).toEqual([["lib/a.ts", "stories/fixtures.ts"]]);
  });

  test("an import that names no file is not skipped", () => {
    const root = tree({ "lib/a.ts": 'import { b } from "./missing";\n' });
    expect(() => faults(root)).toThrow("lib/a.ts imports './missing', which is no file here");
  });

  test("files that import each other round a loop are found, wherever it runs", () => {
    const root = tree({
      "lib/a.ts": 'import type { b } from "./b";\n',
      "lib/b.ts": 'import type { c } from "./c";\n',
      "lib/c.ts": 'import type { a } from "./a";\n',
      "lib/d.ts": 'import type { a } from "./a";\n',
    });
    expect(cyclesOf(root)).toEqual([["lib/a.ts", "lib/b.ts", "lib/c.ts"]]);
  });
});
