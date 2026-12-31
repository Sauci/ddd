import { defineConfig } from "@playwright/test";

// What Chromium is told to switch off: all that Playwright 1.63 tells it to, and
// `TcpPortRandomizationWin`. With that one on, Chromium asks Windows for a random port for each of
// its connections, and Windows refuses one now and then though thousands are free
// (https://crbug.com/572515601): a page then does not load, with `net::ERR_NO_BUFFER_SPACE`.
// Chromium takes the last such list alone, so Playwright's names are repeated here, and a journey
// of helpers.spec.ts compares the two. From 1.65 on Playwright names it itself, and this can go.
const SWITCHED_OFF = [
  "AvoidUnnecessaryBeforeUnloadCheckSync",
  "DestroyProfileOnBrowserClose",
  "DialMediaRouteProvider",
  "GlobalMediaControls",
  "HttpsUpgrades",
  "LensOverlay",
  "MediaRouter",
  "PaintHolding",
  "ThirdPartyStoragePartitioning",
  "BlockOriginHeaderModificationOnRedirect",
  "Translate",
  "AutoDeElevate",
  "OptimizationHints",
  "msForceBrowserSignIn",
  "msEdgeUpdateLaunchServicesPreferredVersion",
  "TcpPortRandomizationWin",
];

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
    launchOptions: { args: [`--disable-features=${SWITCHED_OFF.join(",")}`] },
    trace: "retain-on-failure",
    // An action - a press, a fill, a hover - whose control is not there, and a wait for a request,
    // a response or an event that does not come, fail within 15 s rather than at the journey's
    // minute. A fetch a route makes is given as long; one of the long poll, which the server may
    // hold 25 s, is given no limit of its own where it is made. An assertion keeps its 10 s
    // (`expect`), and a navigation has no limit but the journey's.
    actionTimeout: 15_000,
  },
});
