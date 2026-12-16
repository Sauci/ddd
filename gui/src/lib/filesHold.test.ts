import { describe, expect, test } from "vitest";
import type { FilesPlanReply, FilesReply, IncludedEntryReply } from "../api/types";
import { type FilesHold, filesHoldAfter, filesHoldOf, filesShown } from "./filesHold";

const PROJECT = "/work/p/project.ddd.json";

/** A plan as `GET /api/files-plan` answers it, with the row it appends and the key it takes out:
 * the description's own change is not read by the hold, so the plan carries none. */
function plan(appended: IncludedEntryReply | null, removed: string | null): FilesPlanReply {
  return {
    revision: 4,
    changes: [{ file: PROJECT, fingerprint: "f1", operations: [], hunks: [] }],
    unjudged: null,
    brings: [],
    kept_by: null,
    appended,
    removed,
  };
}

function entry(index: number, text: string, key: string): IncludedEntryReply {
  return { index, entry: text, names: true, key, files: [key], findings: 0 };
}

const UNITS = entry(0, "units.ddd.json", "/work/p/units.ddd.json");
const PATTERN: IncludedEntryReply = {
  index: 1,
  entry: "components/*.ddd.json",
  names: false,
  key: "/work/p/components/*.ddd.json",
  files: ["/work/p/components/c00000.ddd.json"],
  findings: 0,
};

function served(revision: number, entries: IncludedEntryReply[]): FilesReply {
  return { revision, project: PROJECT, entries, creatable: ["component"] };
}

describe("what the Files tab holds of its own Apply", () => {
  test("New file's or Add's: the row the plan appends, as the plan sends it", () => {
    const row = entry(2, "bench.ddd.json", "/real/p/bench.ddd.json");
    expect(filesHoldOf(7, plan(row, null), PROJECT)).toEqual({ edit: 7, entry: row, landed: null });
  });

  test("the row's key is the plan's own, whatever the entry's words say", () => {
    // An entry through a link, or in other capitals than its file's: the server keys the row by
    // where it leads, and the hold takes that key and no other.
    const row = entry(2, "link/X1.DDD.JSON", "/real/p/x1.ddd.json");
    expect(filesHoldOf(8, plan(row, null), PROJECT)).toMatchObject({
      entry: { entry: "link/X1.DDD.JSON", key: "/real/p/x1.ddd.json" },
    });
  });

  test("Remove's: the key the plan takes out, as the plan sends it", () => {
    expect(filesHoldOf(9, plan(null, "/work/p/units.ddd.json"), PROJECT)).toEqual({
      edit: 9,
      removed: "/work/p/units.ddd.json",
      landed: null,
    });
  });

  test("a plan with no change to the description the tab shows holds nothing", () => {
    const row = entry(2, "x.ddd.json", "/work/p/x.ddd.json");
    expect(filesHoldOf(8, plan(row, null), "/other/project.ddd.json")).toBeNull();
    expect(
      filesHoldOf(9, plan(null, "/work/p/units.ddd.json"), "/other/project.ddd.json"),
    ).toBeNull();
  });

  test("a plan that appends no row and takes out no key holds nothing", () => {
    expect(filesHoldOf(8, plan(null, null), PROJECT)).toBeNull();
  });
});

describe("how long the tab holds what it added", () => {
  const held: FilesHold = {
    edit: 7,
    entry: entry(2, "bench.ddd.json", "/work/p/bench.ddd.json"),
    landed: null,
  };
  const before = served(4, [UNITS, PATTERN]);
  const none: ReadonlyMap<number, number> = new Map();

  test("nothing held, nothing to hold", () => {
    expect(filesHoldAfter(null, none, { revision: 4, edits: 6 }, before)).toBeNull();
  });

  test("held while the answer is the one from before the edit", () => {
    expect(filesHoldAfter(held, none, { revision: 4, edits: 6 }, before)).toBe(held);
  });

  test("ended, for good, once an answer carries the entry at its own place", () => {
    const after = served(4, [UNITS, PATTERN, entry(2, "bench.ddd.json", "/work/p/bench.ddd.json")]);
    expect(filesHoldAfter(held, none, { revision: 4, edits: 7 }, after)).toBeNull();
  });

  test("another entry at its place is not it", () => {
    const other = served(4, [UNITS, PATTERN, entry(2, "other.ddd.json", "/work/p/other.ddd.json")]);
    expect(filesHoldAfter(held, none, { revision: 4, edits: 6 }, other)).toBe(held);
  });

  test("with no state yet, held as it is", () => {
    expect(filesHoldAfter(held, none, null, before)).toBe(held);
  });

  test("an entry of the same words at another place is not it", () => {
    const named = served(4, [UNITS, entry(1, "bench.ddd.json", "/work/p/bench.ddd.json")]);
    expect(filesHoldAfter(held, none, { revision: 4, edits: 6 }, named)).toBe(held);
  });

  test("ended at once by the page's own undo of the edit", () => {
    expect(filesHoldAfter(held, new Map([[7, 8]]), { revision: 4, edits: 6 }, before)).toBeNull();
  });

  test("stamped with the first revision the page sees include the edit", () => {
    expect(filesHoldAfter(held, none, { revision: 5, edits: 7 }, before)).toEqual({
      ...held,
      landed: 5,
    });
  });

  test("ended once an answer of that revision, or a later one, has come, whatever it says", () => {
    const stamped = { ...held, landed: 5 };
    expect(filesHoldAfter(stamped, none, { revision: 5, edits: 7 }, before)).toBe(stamped);
    expect(filesHoldAfter(stamped, none, { revision: 5, edits: 7 }, served(5, [UNITS]))).toBeNull();
  });

  test("before any answer, held as it is", () => {
    expect(filesHoldAfter(held, none, { revision: 4, edits: 6 }, undefined)).toBe(held);
  });
});

describe("how long the tab holds what it removed", () => {
  const held: FilesHold = { edit: 9, removed: "/work/p/units.ddd.json", landed: null };
  const before = served(4, [UNITS, PATTERN]);
  const none: ReadonlyMap<number, number> = new Map();

  test("held while the answer still carries an entry of that key", () => {
    expect(filesHoldAfter(held, none, { revision: 4, edits: 8 }, before)).toBe(held);
  });

  test("an entry of that key at another place, or of other words, is one all the same", () => {
    const moved = served(4, [PATTERN, { ...UNITS, index: 1, entry: "./units.ddd.json" }]);
    expect(filesHoldAfter(held, none, { revision: 4, edits: 8 }, moved)).toBe(held);
  });

  test("ended, for good, once an answer carries no entry of that key", () => {
    const after = served(4, [{ ...PATTERN, index: 0 }]);
    expect(filesHoldAfter(held, none, { revision: 4, edits: 9 }, after)).toBeNull();
  });

  test("a pattern's file of that key is no entry of it: its row is the pattern's", () => {
    const kept = served(4, [{ ...PATTERN, index: 0, files: ["/work/p/units.ddd.json"] }]);
    expect(filesHoldAfter(held, none, { revision: 4, edits: 9 }, kept)).toBeNull();
  });

  test("ended at once by the page's own undo of the edit", () => {
    expect(filesHoldAfter(held, new Map([[9, 10]]), { revision: 4, edits: 8 }, before)).toBeNull();
  });

  test("stamped with the first revision the page sees include the edit", () => {
    expect(filesHoldAfter(held, none, { revision: 5, edits: 9 }, before)).toEqual({
      ...held,
      landed: 5,
    });
  });

  test("ended once an answer of that revision, or a later one, has come, whatever it says", () => {
    const stamped = { ...held, landed: 5 };
    expect(filesHoldAfter(stamped, none, { revision: 5, edits: 9 }, before)).toBe(stamped);
    expect(filesHoldAfter(stamped, none, { revision: 5, edits: 9 }, served(5, [UNITS]))).toBeNull();
  });
});

describe("what the tab draws", () => {
  const before = served(4, [UNITS, PATTERN]);

  test("the answer itself while nothing is held", () => {
    expect(filesShown(null, before)).toBe(before);
  });

  test("the answer with the held entry after its own, the answer left as it was", () => {
    const held: FilesHold = {
      edit: 7,
      entry: entry(2, "bench.ddd.json", "/work/p/bench.ddd.json"),
      landed: null,
    };
    expect(filesShown(held, before)).toEqual(served(4, [UNITS, PATTERN, held.entry]));
    expect(before.entries).toEqual([UNITS, PATTERN]);
  });

  test("the answer without every entry of the key removed, the answer left as it was", () => {
    const twice = served(4, [UNITS, PATTERN, { ...UNITS, index: 2, entry: "./units.ddd.json" }]);
    const held: FilesHold = { edit: 9, removed: "/work/p/units.ddd.json", landed: null };
    expect(filesShown(held, twice)).toEqual(served(4, [PATTERN]));
    expect(twice.entries).toHaveLength(3);
  });

  test("a pattern matching the file removed keeps its own row and its child of that file", () => {
    const pattern = { ...PATTERN, files: ["/work/p/units.ddd.json"] };
    const held: FilesHold = { edit: 9, removed: "/work/p/units.ddd.json", landed: null };
    expect(filesShown(held, served(4, [UNITS, pattern]))).toEqual(served(4, [pattern]));
  });
});
