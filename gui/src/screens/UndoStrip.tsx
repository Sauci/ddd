import { skipToken, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { getUndo } from "../api/client";
import type { State, UndoPreview } from "../api/types";
import { UndoStripView } from "../components/UndoStripView";
import { putBackOf, type Write } from "../lib/announcing";
import {
  type Answering,
  answerOf,
  askedAgainAfterUndo,
  heldUnder,
  holding,
  onItsWay,
  previewAsked,
  previewRefused,
  settledAnswering,
  type UndoRefused,
  undoRefused,
  undoShown,
} from "../lib/undo";
import { ownEdits } from "../state/edits";
import { writeUndo } from "../state/writing";

interface Props {
  state: State | null;
  /** The server stopped answering: nothing can be written. */
  stopped: boolean;
}

/**
 * The Undo control in a page's heading, after the controls beside the page's name: the last edit
 * this session wrote, previewed before any of it is put back.
 *
 * The preview is asked for only once the strip is open, and keyed by the entry and the revision,
 * so that a file changing on disk - or another window undoing first - is noticed without a request
 * of its own: once at a time for an entry, and not while the strip holds a `stale` refusal of it
 * (`previewAsked`), which the reader may ask again from the strip. A refusal of the Put back,
 * whatever its code, is held for the entry the reader pressed for until their next choice in the
 * strip - Put back pressed again, the files read again, or the strip closed - as the panels hold
 * theirs, and a revision landing - the one a refusal of the entry on top asks for, within
 * milliseconds (refusing one no longer on top asks for none) - never takes it away (`Refused`,
 * lib/refusals.ts), but for a `stale` one of an entry back on top from under a newer one
 * (`heldUnder`). So is a refusal of the preview `stale`: a file the entry would put back gone,
 * changed on disk, or unreadable. What the strip offers beside them is `undoShown`'s:
 * - the server takes an entry off the stack with a refusal of either where the disk moved past
 *   it, a file gone or changed (16:M23), and once the state says so the strip says why it went
 *   beside the entry under it, which it offers whole without being closed - or, with none left,
 *   says so until it is closed;
 * - a refusal that leaves the entry on top - a file that could not be read or written - is said
 *   beside that entry as it stands, the strip never closed between (R22): a file that could not
 *   be written, the entry is offered again to be pressed once the reader has mended it; one that
 *   could not be read, the files are read again once the reader asks, which lets the sentence go,
 *   and the entry is offered whole once they are.
 *
 * An undo answered, every query `askedAgainAfterUndo` names is asked for again at once: the files
 * are back before the revision says so.
 */
export function UndoStrip({ state, stopped }: Props) {
  const queries = useQueryClient();
  const [open, setOpen] = useState(false);
  const [changesShown, setChangesShown] = useState(false);
  const [held, setHeld] = useState<readonly UndoRefused[]>([]);
  // Whether the strip is open as a preview's answer comes, which may be after the reader closed
  // it: closing it is their choice, and a refusal coming after is not held, so that no word of
  // it - nor "Nothing left to undo" - stands beside the name with the strip closed.
  const opened = useRef(open);
  useEffect(() => {
    opened.current = open;
  }, [open]);
  const undoable = state?.undoable ?? null;
  const revision = state?.revision;
  // The answer the strip keeps to an entry's preview (`answerOf`, `settledAnswering`): the one on
  // its way, whatever the strip does meanwhile, and once it has come, a `stale` refusal of it the
  // strip holds, until the reader's next choice. A revision landing keys the preview anew, and
  // asked of the server then, the same entry was asked a second time - the server, having taken it
  // off with the first answer, refused the second as no longer on top, and the strip said twice
  // that it can no longer be undone (16:M23). Decided at the ask, not at the drawing: an ask
  // between the answer coming and its refusal being drawn gets that refusal, and sends nothing.
  const answering = useRef<Answering<Promise<UndoPreview>> | null>(null);
  // The reader's next choice in the strip - Put back, closing it, reading the files again - lets go
  // of every refusal it says, and of the answer kept with one; an answer still on its way stays its
  // entry's (`onItsWay`), so that no second request for that entry leaves while one is out,
  // whatever the strip did meanwhile.
  const letGo = () => {
    setHeld([]);
    answering.current = onItsWay(answering.current);
  };
  // What the strip holds as the state names its top (`heldUnder`): an entry a newer one covers may
  // come back to the top - another window undoing the newer edit, or the server taking it off -
  // and is offered whole then, a `stale` refusal of it gone as it is drawn, never said for a frame.
  // Kept so once drawn, as an update of what is held by then, so that a refusal come since stays.
  // No answer of the covered entry is kept by then: the newer one's preview, asked as it is drawn,
  // takes its place (`answerOf`, one entry's at a time), and the one come back is asked anew.
  const standing = heldUnder(held, undoable);
  useEffect(() => {
    if (standing !== held) setHeld((before) => heldUnder(before, undoable));
  }, [held, standing, undoable]);
  // No preview of the entry on top while the strip holds a `stale` refusal of it (`previewAsked`).
  const asks = undoable !== null && previewAsked(standing, undoable);
  const preview = useQuery({
    queryKey: ["undo", undoable?.at, revision],
    queryFn:
      !open || undoable === null || !asks
        ? skipToken
        : () => {
            const known = answerOf(answering.current, undoable);
            if (known !== null) return known;
            let kept = false;
            const answer = getUndo(undoable.at).catch((error: unknown) => {
              // Held as the answer comes, of the entry this query was asked for, where the server
              // took that entry off the stack with it: the state naming the one under it can reach
              // the page before this answer does, which moves the strip to that entry's query, and
              // a refusal held only once the strip saw it refused was then never seen at all.
              const refused = error instanceof Error ? previewRefused(error, undoable) : null;
              if (refused !== null && opened.current) {
                kept = true;
                setHeld((before) => holding(before, refused));
              }
              throw error;
            });
            answering.current = { at: undoable.at, answer, come: false };
            const settled = () => {
              answering.current = settledAnswering(answering.current, answer, kept);
            };
            answer.then(settled, settled);
            return answer;
          },
    retry: false,
  });
  const undo = useMutation({
    // The entry the reader pressed for, which the refusal, if any, is of, and what its preview says
    // it puts back, for the heading to say once it has (16:I13).
    mutationFn: ({ at, putBack }: { at: number; label: string; putBack: Write | undefined }) =>
      writeUndo(at, fetch, ownEdits, putBack),
    onMutate: letGo,
    onSuccess: () => {
      setOpen(false);
      setChangesShown(false);
    },
    onError: (error, entry) => setHeld((before) => holding(before, undoRefused(error, entry))),
    // An undo is answered once its files are back, its analysis following: whatever on screen
    // draws what it put back asks again now, rather than when the revision moves.
    onSettled: () =>
      queries.invalidateQueries({ predicate: (query) => askedAgainAfterUndo(query.queryKey) }),
  });
  const shown = undoShown(standing, state, preview);
  if (shown.label === null) return null;
  return (
    <UndoStripView
      label={shown.label}
      open={open}
      onOpen={(next) => {
        setOpen(next);
        // Closing the strip is the reader's choice that lets every refusal it says go.
        if (!next) {
          setChangesShown(false);
          letGo();
        }
      }}
      refusals={shown.refusals}
      // The preview is asked of the entry the button names (`?at=`), and the server refuses it as
      // that entry being no longer on top where another edit, or another window's undo, came
      // there after this page's last state. An answer is offered only where it names the entry
      // the button does (`undoShown`).
      preview={shown.preview}
      reading={shown.reading}
      onAskAgain={
        shown.askAgain
          ? () => {
              // A choice of the reader's in the strip, as Put back is: what it says goes with it.
              // A preview held back for a refusal the strip held is asked as that refusal goes;
              // one asked and refused is asked again here.
              letGo();
              if (asks) void preview.refetch();
            }
          : null
      }
      asking={preview.isFetching}
      changesShown={changesShown}
      onChangesShown={setChangesShown}
      onUndo={() => {
        if (shown.preview === null) return;
        const { at, label } = shown.preview;
        undo.mutate({ at, label, putBack: putBackOf(shown.preview) });
      }}
      busy={stopped || undo.isPending}
    />
  );
}
