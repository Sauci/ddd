import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The compiled pages go where the Python package serves them from; git ignores that directory
// and the wheel carries it.
//
// The unit tests run in node, without a DOM, and the coverage gate holds `src/api`, `src/lib` and
// `src/state` at every line and branch. So the page keeps a rule: no `.tsx` file is to hold a
// decision of the page's domain, nor anything else a test ought to reach. Each belongs in those
// three folders, and a screen, a view or a hook of `src/hooks` only wires it to what the reader
// sees. The journeys (e2e/) drive the compiled pages in a browser. They run the screens' code but
// check only what they assert, not every branch they pass through: a choice left in a `.tsx` file
// is checked by whichever journey happens to assert what it decides, or by none.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../src/ddd/gui/static",
    emptyOutDir: true,
  },
  test: {
    include: ["src/**/*.test.ts"],
    environment: "node",
    coverage: {
      provider: "v8",
      include: ["src/api/**/*.ts", "src/lib/**/*.ts", "src/state/**/*.ts"],
      exclude: ["src/**/*.test.ts"],
      reporter: ["text"],
      thresholds: { 100: true },
    },
  },
});
