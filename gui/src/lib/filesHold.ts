import type { FilesPlanReply, FilesReply, IncludedEntryReply, State } from "../api/types";

/**
 * What the Files tab holds of one Apply of its own - New file's, Add's or Remove's - until
 * `GET /api/files` shows it (Rulings F2 and F6, Ruling T6-1's hold: the page holds what it applied
 * wherever an answer would otherwise show the old state). The tab asks for its entries again once
 * the edit is answered, but `GET /api/files` reads the includes off the disk while the edit's own
 * analysis runs beside it, and its answer can come later than spec §3's 500 ms for an Apply's own
 * change; until it does, the tab would draw the entries from before the edit. What the edit
 * changed is drawn from the plan the page applied instead, as the answer will list it: the entry
 * New file or Add appended (`FilesAdded`), or no entry of the key Remove took out
 * (`FilesRemoved`).
 */
export type FilesHold = FilesAdded | FilesRemoved;

interface Held {
  /** The number the edit was answered with. */
  edit: number;
  /** The first revision the page saw include the edit; `null` until one has. */
  landed: number | null;
}

/** What New file or Add appended. */
export interface FilesAdded extends Held {
  /** The entry the plan appended (`FilesPlanReply.appended`), as the plan sends it and
   * `GET /api/files` will list it: naming its file - the one New file creates, or the one Add
   * names - with no finding of the revision's own at it, the revision having never read it. The
   * tab's row for it reads "not read by the last analysis" until the revision that read the file
   * reaches the page, and what that revision says of the file after it. */
  entry: IncludedEntryReply;
}

/** What Remove took out. */
export interface FilesRemoved extends Held {
  /** The key the plan takes out (`FilesPlanReply.removed`), as the plan sends it - every entry of
   * which it takes out of the includes, whatever its words or its place: an entry's key is its
   * path as the server resolved it, the very key `GET /api/files` lists the entry by. A pattern
   * left that matches the file is no entry of that key, and keeps its own row and its child row
   * of the file, as the server keeps the file in the project (`FilesPlanReply.kept_by`). */
  removed: string;
}

/**
 * What the tab holds of an edit answered as `edit`, applying `plan`: for New file and Add, the
 * row the plan appends (`FilesPlanReply.appended`), keyed as `GET /api/files` will key it - the
 * server makes it by the rule that lists the entries, so an entry through a link, or in other
 * capitals than its file's where the file system ignores them, is keyed as the list keys it, and
 * the row's join to `State.files` reads the file as soon as the revision that read it reaches the
 * page; for Remove, the key the plan takes out (`FilesPlanReply.removed`). Both are taken as the
 * plan sends them: nothing here reads the operations, joins a path or folds a `..`. `null` where
 * no change of the plan is to `project`, the description the tab shows (`FilesReply.project`) -
 * a plan made for another project holds nothing here - or where the plan appends no entry and
 * takes out no key.
 */
export function filesHoldOf(edit: number, plan: FilesPlanReply, project: string): FilesHold | null {
  if (!plan.changes.some((change) => change.file === project)) return null;
  if (plan.appended !== null) return { edit, entry: plan.appended, landed: null };
  if (plan.removed !== null) return { edit, removed: plan.removed, landed: null };
  return null;
}

/**
 * The hold as it stands once `served` - the tab's last answer, `undefined` before any - and
 * `state` have come: ended for good, `null`, once an answer shows the edit (`shows`), once the
 * page's own undo has put the edit back (`undone`, the Undo strip's), or once an answer of the
 * first revision the page saw include the edit, or of a later one, has come, whatever it says;
 * else stamped with that revision the first time the state includes the edit; else the very same
 * hold, so that the page can tell nothing changed. Ended, it never comes back: an entry taken out
 * again after an answer carried it - by the tab's own Remove - is not drawn again, and an entry
 * put back after an answer left it out - by the page's own undo, or another window - is drawn as
 * the answers list it.
 */
export function filesHoldAfter(
  hold: FilesHold | null,
  undone: ReadonlyMap<number, number>,
  state: Pick<State, "revision" | "edits"> | null,
  served: FilesReply | undefined,
): FilesHold | null {
  if (hold === null) return null;
  if (undone.has(hold.edit)) return null;
  if (served !== undefined) {
    if (shows(served, hold)) return null;
    if (hold.landed !== null && served.revision >= hold.landed) return null;
  }
  if (hold.landed !== null) return hold;
  if (state === null || state.edits < hold.edit) return hold;
  return { ...hold, landed: state.revision };
}

/** Whether `served` shows what `hold` holds: the entry appended, the same words at the same index;
 * or, for a removal, no entry of the key taken out left. */
function shows(served: FilesReply, hold: FilesHold): boolean {
  if ("entry" in hold) {
    return served.entries.some(
      (each) => each.index === hold.entry.index && each.entry === hold.entry.entry,
    );
  }
  return !served.entries.some((each) => each.key === hold.removed);
}

/** What the tab draws of `served`: the answer itself, with the held entry after its own while
 * an addition is held - appended, as the plan appends it - and without every entry of the key
 * while a removal is. The answer itself is left as it was. */
export function filesShown(hold: FilesHold | null, served: FilesReply): FilesReply {
  if (hold === null) return served;
  if ("entry" in hold) return { ...served, entries: [...served.entries, hold.entry] };
  return { ...served, entries: served.entries.filter((each) => each.key !== hold.removed) };
}
