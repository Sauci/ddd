import { defineConfig } from "@playwright/test";

// One worker: every test starts its own `ddd gui` over its own copy of the demo, and the journeys
// are few. Locally, PLAYWRIGHT_CHANNEL=msedge drives the installed Edge, which needs no download.
export default defineConfig({
  testDir: "e2e",
  // mapped.spec.ts needs a drive mapped to a network share, which CI's windows chromium leg
  // makes (ci.yml) and names in DDD_MAPPED_DRIVE: everywhere else it is left out, not skipped.
  testIgnore: process.env.DDD_MAPPED_DRIVE ? [] : ["**/mapped.spec.ts"],
  // A journey drives the compiled pages, not their sources: a run over pages older than what they
  // are built from stops before any journey, saying so.
  globalSetup: "./playwright.setup.ts",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  workers: 1,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    browserName: "chromium",
    ...(process.env.PLAYWRIGHT_CHANNEL ? { channel: process.env.PLAYWRIGHT_CHANNEL } : {}),
    trace: "retain-on-failure",
    // An action - a press, a fill, a hover - whose control is not there, and a wait for a request,
    // a response or an event that does not come, fail within 15 s rather than at the journey's
    // minute. A fetch a route makes is given as long; one of the long poll, which the server may
    // hold 25 s, is given no limit of its own where it is made. An assertion keeps its 10 s
    // (`expect`), and a navigation has no limit but the journey's.
    actionTimeout: 15_000,
  },
});
