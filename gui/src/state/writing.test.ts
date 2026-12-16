import { describe, expect, test, vi } from "vitest";
import { ApiError } from "../api/client";
import type { Changes } from "../api/types";
import { OwnEdits, ownEdits } from "./edits";
import { writeEdit, writeUndo } from "./writing";

/** A fetch answering `body` with `status`, as the client's own tests make theirs. */
function answering(status: number, body: string) {
  return vi.fn(async (_path: string, _init?: RequestInit) => new Response(body, { status }));
}

/** An edit as the page posts one: what it changes matters to none of the tests below. */
const CHANGES: Changes = {
  changes: [{ file: "a", fingerprint: "x", operations: [{ op: "remove", pointer: "a" }] }],
  label: "the unit of ValueA",
};

const REFUSED = '{"error": "stale", "message": "a.ddd.json changed on disk"}';

describe("the page's own edits", () => {
  test("an edit answered notes the number the server gave it", async () => {
    const edits = new OwnEdits();
    await writeEdit(CHANGES, answering(200, '{"edit": 4, "files": []}'), edits);
    expect(edits.newest()).toBe(4);
  });

  test("an edit answered notes its label and the files it wrote, for the heading to say", async () => {
    const edits = new OwnEdits();
    const reply =
      '{"edit": 4, "files": [{"path": "/p/a.ddd.json", "fingerprint": "f"}, ' +
      '{"path": "/p/b.ddd.json", "fingerprint": "g"}]}';
    await writeEdit(CHANGES, answering(200, reply), edits);
    expect(edits.last()).toEqual({
      edit: 4,
      write: {
        kind: "wrote",
        label: "the unit of ValueA",
        files: ["/p/a.ddd.json", "/p/b.ddd.json"],
      },
    });
  });

  test("an undo answered notes the number the server gave it, and the edit it put back", async () => {
    const edits = new OwnEdits();
    await writeUndo(3, answering(200, '{"edit": 5}'), edits);
    expect(edits.newest()).toBe(5);
    expect(edits.undone()).toEqual(new Map([[3, 5]]));
    expect(edits.last()).toBeNull();
  });

  test("an undo answered notes what it put back, where told", async () => {
    const edits = new OwnEdits();
    const putBack = {
      kind: "put back",
      label: "the unit of ValueA",
      files: ["/p/a.ddd.json"],
    } as const;
    await writeUndo(3, answering(200, '{"edit": 5}'), edits, putBack);
    expect(edits.last()).toEqual({ edit: 5, write: putBack });
  });

  test("an edit or an undo refused notes nothing", async () => {
    const edits = new OwnEdits();
    await expect(writeEdit(CHANGES, answering(409, REFUSED), edits)).rejects.toBeInstanceOf(
      ApiError,
    );
    await expect(writeUndo(3, answering(409, REFUSED), edits)).rejects.toBeInstanceOf(ApiError);
    expect(edits.newest()).toBe(0);
    expect(edits.undone()).toEqual(new Map());
  });

  test("by default each is noted into the page's own", async () => {
    await writeEdit(CHANGES, answering(200, '{"edit": 2, "files": []}'));
    expect(ownEdits.newest()).toBe(2);
    await writeUndo(2, answering(200, '{"edit": 3}'));
    expect(ownEdits.newest()).toBe(3);
  });
});
