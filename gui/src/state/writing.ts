import { type Fetch, postEdit, postUndo } from "../api/client";
import type { Changes, EditReply, UndoReply } from "../api/types";
import type { Write } from "../lib/announcing";
import { type OwnEdits, ownEdits } from "./edits";

/**
 * An edit written, answered once it is: its number is noted into `edits`, the page's own by
 * default, as soon as the answer arrives, with its label and the files it wrote, for the heading
 * to say. A refused edit notes nothing. The one way the page writes an edit, so that none is left
 * out of what says the revision on screen has caught up with it.
 */
export const writeEdit = async (
  changes: Changes,
  fetchImpl: Fetch = fetch,
  edits: OwnEdits = ownEdits,
): Promise<EditReply> => {
  const reply = await postEdit(changes, fetchImpl);
  edits.wrote(reply.edit, {
    kind: "wrote",
    label: changes.label,
    files: reply.files.map((file) => file.path),
  });
  return reply;
};

/**
 * An undo of the edit numbered `at`, answered once the files are back: its number is noted into
 * `edits` as an edit's is, with the edit it put back and, where told, what that was (`putBack`:
 * the preview's label and files), for the heading to say. A refused undo notes nothing.
 */
export const writeUndo = async (
  at: number,
  fetchImpl: Fetch = fetch,
  edits: OwnEdits = ownEdits,
  putBack?: Write,
): Promise<UndoReply> => {
  const reply = await postUndo(at, fetchImpl);
  edits.undid(at, reply.edit, putBack);
  return reply;
};
