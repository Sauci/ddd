import { skipToken, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, useSyncExternalStore } from "react";
import { getCellsPlan, getValuePlan, getValues, getValuesPlan, postEdit } from "../api/client";
import type { State, ValuesReply } from "../api/types";
import { useUpdating } from "../app/updating";
import { useDebounced } from "../app/useDebounced";
import { useKept } from "../app/useKept";
import { useWritten } from "../app/useWritten";
import { ValuesGridView } from "../components/ValuesGridView";
import { drawable, type Pasted, pasted, type TypedCell } from "../lib/objectValues";
import { planEdit } from "../lib/projectUnits";
import { offerShown, refusalOf } from "../lib/refusals";
import { planOffered, typedOffer, typedPlan, withComma, withTyped } from "../lib/typedCells";
import { gated, planShown } from "../lib/typing";
import { pasteLabel, valuesLabel } from "../lib/undo";
import { planning } from "../lib/units";
import {
  appliesOver,
  holdAfter,
  holdOf,
  type ValuesHold,
  valuesShown,
  type Written,
  writtenBy,
} from "../lib/valuesHold";
import { ownEdits } from "../state/edits";
import { Banner } from "../ui/Banner";
import { Button } from "../ui/Button";
import { PageHeading } from "../ui/PageHeading";
import { UpdatingStatus } from "../ui/UpdatingNote";
import { UndoStrip } from "./UndoStrip";

interface Props {
  /** The object whose values this grid shows - the route's own `variable`. */
  name: string;
  /** The file the route was opened from - the route's own `file`, not necessarily the object's
   * own producer (spec 5.4): what names and is returned to by "Back to". */
  file: string;
  state: State;
  stopped: boolean;
  onBack: () => void;
}

/**
 * The open project's values grid (spec 5.4): one object's `init` against its axes, read fresh at
 * every revision, with the mutation that sets the cells typed into it, held together as one plan
 * (`typedCells.ts`, decision 16.2), or a whole pasted table of them (part 9). `ValuesGridView`
 * draws all of it from props - the raw/physical toggle, the cells typed into and Show changes
 * live here, the way `ValuesGridView.stories.tsx`'s own `View` keeps them for a story.
 *
 * Two refusals are this screen's own rather than the component's: `GET /api/values` refused the
 * name - it is declared no longer, or its shape is more than a grid draws - or it has no cell for
 * a value to sit in (a list written for an object of no shape, reached by a finding filed on one
 * or by typing the address by hand) - `drawable` refuses that grid too, and a text-stated object
 * is `ValuesGridView`'s own sentence to say, not repeated here. A scalar is a grid of one cell,
 * typed into and planned as any cell is. Each of them keeps the heading and the way back.
 *
 * Cells typed into and a table pasted are two ways to reach the same mutation (spec 3's "a
 * paste is a second way to reach `init`"), so only one owns the preview, the sentence and Apply
 * at a time: `pastedRows` and `typed` are cleared by each other's own action - a table pasted
 * takes the place of every cell typed before it, and a cell typed after it takes the table's -
 * and `shownPlan`/`shownSentence`/`label` below choose between the two once, rather than at each
 * prop. One value pasted into a cell is a cell typed (`pastedValue`, decision 15.2): its field
 * hands it over through `onTyped`, never `onPaste`, and it joins the cells typed before it.
 *
 * What an Apply wrote shows at once (spec 6): `GET /api/values` answers what the last analysis
 * read, so while the grid stays open it holds the values its own Apply wrote - and, once the Undo
 * strip puts that Apply back, the values from before it - until an answer of a revision including
 * that edit has come, when the hold ends (`valuesShown`, stamped by `holdAfter`). The hold is the
 * open grid's own: a grid left and opened again within the analysis shows the server's answer,
 * under the note, until the analysis lands. No Apply is planned over an older revision's answer
 * kept on screen (`appliesOver`), so the values a hold keeps from before its Apply are the page's
 * revision's own; over what the grid holds of its own Apply, the server refuses a plan
 * `analysing` until that Apply is analysed.
 */
export function ValuesPage({ name, file, state, stopped, onBack }: Props) {
  const queries = useQueryClient();
  const updating = useUpdating();
  // What the heading says the page last wrote, on this variable's grid.
  const writtenLine = useWritten(`${file} ${name}`);
  const revision = state.revision;
  // The component named by the file the route carries - "Back to" both says and returns to the
  // same place, which the object's own owner cannot always promise (spec 5.4). Resolved once,
  // for every branch below to share, from `State.files`' own `name` - the answer to `GET
  // /api/state` already carries it, so this asks the server for nothing new.
  const backTo = state.files.find((entry) => entry.path === file)?.name ?? "component";
  const values = useQuery({
    queryKey: ["values", name, revision],
    queryFn: () => getValues(name),
    // The grid does not blink on every revision: the shape or the numbers may have changed, but
    // the table stays up while the next revision's answer is read.
    placeholderData: (previous) => previous,
  });
  const answer = useKept(values, JSON.stringify(["values", name]));
  // What this grid's last Apply wrote, and the edits the page's undos put back - the Undo strip's,
  // which tell the grid its Apply was undone. The hold is stamped with the first revision the page
  // sees include its last edit (`holdAfter`), and ends once an answer of that revision has come.
  const [hold, setHold] = useState<ValuesHold | null>(null);
  const undone = useSyncExternalStore(ownEdits.subscribe, ownEdits.undone);
  const holding = holdAfter(hold, undone, state);
  if (holding !== hold) setHold(holding);
  const shown = answer === undefined ? undefined : valuesShown(holding, undone, state, answer);
  // Whether an Apply may be planned over the values shown: not over an older revision's answer
  // kept on screen (`appliesOver`).
  const current = shown !== undefined && appliesOver(shown, state);

  const [physical, setPhysical] = useState(true);
  // Every cell typed into, held until an Apply writes them or a pasted table takes their place
  // (`withTyped`): each keeps the reading it was typed in, so the toggle changes what it shows,
  // never what it sets.
  const [typed, setTyped] = useState<readonly TypedCell[]>([]);
  const [changesShown, setChangesShown] = useState(false);
  // A refused apply, if any, in the page's own words (`refusalOf`), whatever its code, a file
  // changed on disk included: held until the reader takes a fresh action - types into a cell
  // again, pastes a fresh table over it, or applies again - exactly as `UnitPanel`'s own fields
  // clear on a fresh choice, and never let go by a revision landing (`Refused`, lib/refusals.ts).
  // Without the paste side of that, a failure left over from an earlier cell apply would sit under
  // a perfectly good pasted table.
  const [failed, setFailed] = useState<string | null>(null);
  // A pasted table's counts, row-major, or `null` where nothing has been pasted; and the
  // sentence a pasted block was refused with, if any - the two ways `onPaste` below can answer,
  // from Task 2's `Pasted`. Held apart from the typed cells so a paste and a typed cell never
  // both hold something (each clears the other's state below).
  const [pastedRows, setPastedRows] = useState<number[][] | null>(null);
  const [pasteRefusal, setPasteRefusal] = useState<string | null>(null);
  // The block last pasted, as the clipboard held it and in the reading it was pasted in, and the
  // value of it whose comma could be a decimal point or a thousands separator, where that is what
  // it was refused for: the reader's answer to what the comma means reads the block again.
  const [pastedText, setPastedText] = useState<{ text: string; physical: boolean } | null>(null);
  const [pasteAmbiguous, setPasteAmbiguous] = useState<string | null>(null);
  // Whether the block pasted had its first row and column taken for a header, which the sentence
  // over its preview says (`Pasted.header`, decision 15.1). Read only while a pasted block owns the
  // offer, and set by every block read (`keepPasted`), so nothing else clears it.
  const [pasteHeader, setPasteHeader] = useState(false);
  // What a block pasted, or read again with the meaning of its comma, answers (`pasted`), kept in
  // one place: its counts or its refusal, the value whose comma it asks about, and its header.
  const keepPasted = (block: Pasted) => {
    setPastedRows(block.rows);
    setPasteRefusal(block.refusal);
    setPasteAmbiguous(block.ambiguous);
    setPasteHeader(block.header);
  };

  // What the cells typed into set, read against the values shown (`typedOffer`): `null` while
  // `shown` has not arrived yet, or one of the cells is refused - `ValuesGridView` finds that same
  // refusal and says it - and none where every cell is empty or typed back to its file's value.
  // The plan asked for them is one element's own, or several elements' each where it stands
  // (`typedPlan`), `null` while they set nothing, which keeps the plan query skipped.
  const offered = shown === undefined ? null : typedOffer(typed, shown);
  const changes = offered === null ? null : offered.changes;
  const cellRequest = shown === undefined || changes === null ? null : typedPlan(shown, changes);
  // A cell is typed into character by character, so its plan is debounced (spec §6): the request
  // changes on every keystroke the same way every other plain field in this part does, one
  // `useDebounced` call covering every cell, as `VariablePanel`'s own settle request is. A pasted
  // table is not: `pastedRows` is set once, by the one paste event, never a stream of keystrokes
  // to wait out, so `table` below keeps asking for its plan at once, as every query in this file
  // did before this task. Task 8's own `appliesOver` gate (`current`) is applied after the
  // debounce, never before it (`gated`, Ruling T12b-1): it closes as a revision lands, so the
  // query never asks for cells over the older answer kept on screen, from the very render the key
  // it shares with `revision` changes in; and once an answer of the new revision has come and it
  // opens again, the cells typed before are asked for at once - nothing was typed meanwhile to
  // wait out. One element is asked of `value-plan`, several of `cells-plan`: each a `set` at its
  // own pointer, the rest of the file as it is.
  const debouncedCell = useDebounced(cellRequest);
  const askedCell = gated(debouncedCell, cellRequest, current);
  const plan = useQuery({
    queryKey: ["value-plan", name, askedCell, revision],
    queryFn:
      askedCell === null
        ? skipToken
        : "cells" in askedCell
          ? () => getCellsPlan({ name, cells: askedCell.cells })
          : () => getValuePlan({ name, at: askedCell.cell.at, raw: askedCell.cell.raw }),
  });
  // The cell plan to draw, why its own fetch was refused if it was, and whether it may still
  // change - `planShown`'s own, `lib/typing.ts` (review fix round 1): this grid has no separate
  // `pending` flag of its own, so `shownPlan`/`shownSentence` below read `shownCell` directly.
  const shownCell = planShown(askedCell, cellRequest, plan);
  // A pasted table's own preview, keyed on the counts themselves so a second, different paste
  // asks again - the same shape `plan` above already takes for one cell, and `getValuesPlan`
  // wants them row-major in one flat list.
  const table = useQuery({
    queryKey: ["values-plan", name, pastedRows, revision],
    queryFn:
      pastedRows === null || !current
        ? skipToken
        : () => getValuesPlan({ name, raw: pastedRows.flat() }),
  });

  // One offer under the grid at a time: whichever of the two was last acted on owns the preview,
  // the sentence and Apply. `pastedRows` is cleared when a cell is typed into and `typed` when
  // a block is pasted (both below), so these never both hold something. `pasteRefusal` alone -
  // `pastedRows` still `null` - is still a paste: a block the parser itself refuses (a wrong
  // shape, a cell that is not a number) never reaches `pastedRows` at all, since `Pasted` (Task
  // 2's) holds exactly one of the two. Gating on `pastedRows` alone would fall through to the
  // cell's own refusal chain below, silently dropping the parser's own sentence for a paste that
  // was never a cell to begin with - driving it through a real browser (`values.spec.ts`'s own
  // "a block of the wrong shape is refused and nothing is written") is what actually found this.
  const pasting = pastedRows !== null || pasteRefusal !== null;
  // Whether a pasted table's plan is on its way (`planning`, lib/units.ts): asked at once, as
  // `table` is keyed; a typed cell's is on its way once its debounce and its gate let it.
  const shownTable = planShown(
    pastedRows === null || !current ? null : pastedRows,
    pastedRows,
    table,
  );
  // What the offer is, the one rule every panel follows (`offerShown`): a refused apply said over
  // the plan its revision answers, and nothing to apply beside the plan's own refusal. The refusal
  // each offer can find for itself is its plan's: a pasted block's own sentence, which asks for no
  // plan at all, or the server's, for the one thing the parser cannot check. A typed cell's own
  // refusal is `ValuesGridView`'s to find, from the cells directly (`typedOffer`), so it is not
  // repeated here - repeating it would only recompute the same sentence a second time for no
  // reader to see any sooner. Never the cell's plan while it is an earlier keystroke's
  // (`shownCell.plan`, already `null` then): that plan is for text the reader has since typed
  // past, and is dropped exactly as one still loading would be.
  const offer = pasting
    ? offerShown(failed, {
        plan: table.data ?? null,
        refusal: pasteRefusal ?? (table.isError ? table.error.message : null),
        pending: shownTable.pending,
      })
    : offerShown(failed, shownCell);
  // A plan that changes nothing is no offer at all (`planOffered`): the server answers one with no
  // file to change (15:M4).
  const shownPlan = planOffered(offer.plan);
  const offerPlanning = planning(offer);
  const shownSentence = offer.refusal;
  // What either offer's own edit is called, for the undo stack: the whole object for a paste,
  // the element or the elements the typed cells set - `pasteLabel`'s and `valuesLabel`'s own
  // difference.
  const label = pasting
    ? pasteLabel(name)
    : shown === undefined || changes === null || changes.length === 0
      ? null
      : valuesLabel(shown.name, changes, shown.shape);
  // What Apply would write, held once it is written.
  const written = writtenBy(pastedRows, cellRequest);

  const apply = useMutation({
    mutationFn: (_applied: { before: ValuesReply; written: Written }) => {
      const edit = shownPlan === null || label === null ? null : planEdit(shownPlan, label);
      if (edit === null) throw new Error("there is nothing to change");
      return postEdit(edit);
    },
    onMutate: () => setFailed(null),
    // Applying clears the cells typed into or the table being pasted and, with them, the plan
    // and the refusal either may have shown; the values this grid reads, the file's own content
    // and every value-plan preview - one cell's and a whole table's - are asked for again, since
    // the edit just spent the fingerprints they were made from. What it wrote is held, over the
    // values the grid showed when it was made, until an answer of a revision including it comes.
    onSuccess: (reply, applied) => {
      setHold(holdOf(reply.edit, applied.before, applied.written));
      setTyped([]);
      setPastedRows(null);
      setPasteRefusal(null);
      setPastedText(null);
      setPasteAmbiguous(null);
      return Promise.all([
        queries.invalidateQueries({ queryKey: ["values"] }),
        queries.invalidateQueries({ queryKey: ["component"] }),
        queries.invalidateQueries({ queryKey: ["value-plan"] }),
        queries.invalidateQueries({ queryKey: ["values-plan"] }),
      ]);
    },
    onError: (error) => setFailed(refusalOf(error)),
  });

  if (answer === undefined) {
    if (values.isError) {
      // Every refusal keeps the heading and the way back, not only the object removed from under
      // the reader (spec 5.4): a grid this cannot draw - a shape of more dimensions than rows of
      // cells - is reached by a typed address or by a finding filed on its own init, and a bare
      // banner would leave the reader on a page holding nothing but the sentence.
      return (
        <section>
          <div className="heading">
            <PageHeading>{name}</PageHeading>
            <Button variant="link" onPress={onBack}>
              Back to {backTo}
            </Button>
            <UpdatingStatus updating={updating} />
          </div>
          <Banner tone="error">{values.error.message}</Banner>
        </section>
      );
    }
    return <p className="quiet">Reading the values…</p>;
  }
  // Past both branches above there is an answer to draw, and `shown` is made from it.
  const reply = shown ?? answer;
  // A server that stopped answering leaves the grid as it was, and says so under its heading.
  const banner = values.isError && <Banner tone="error">{values.error.message}</Banner>;
  if (!drawable(reply) && reply.stated !== "text") {
    // A list written for an object of no shape: no cell for a value to sit in, the same words
    // `object_values.py`'s own `set_cell` refuses one with - reached by the Shape button of a
    // declaration of no shape initialised with a list - its row says a grid opens, the server
    // answering the values it holds - by a finding on it, or by a typed address.
    return (
      <section>
        <div className="heading">
          <PageHeading>{reply.name}</PageHeading>
          <Button variant="link" onPress={onBack}>
            Back to {backTo}
          </Button>
          <UpdatingStatus updating={updating} />
        </div>
        {banner}
        <p className="quiet">{`'${reply.name}' has no cell for a value to sit in`}</p>
      </section>
    );
  }
  return (
    <ValuesGridView
      reply={reply}
      updating={updating}
      backTo={backTo}
      banner={banner}
      undoStrip={<UndoStrip state={state} stopped={stopped} />}
      written={writtenLine}
      physical={physical}
      typed={typed}
      plan={shownPlan}
      planning={offerPlanning}
      refusal={shownSentence}
      changesShown={changesShown}
      busy={stopped || apply.isPending}
      onPhysical={setPhysical}
      onTyped={(cell) => {
        setTyped((held) => withTyped(held, cell));
        setFailed(null);
        setPastedRows(null);
        setPasteRefusal(null);
        setPastedText(null);
        setPasteAmbiguous(null);
      }}
      onChangesShown={setChangesShown}
      // Offered only once a plan of what is written has come, so there is always something here.
      onApply={() => {
        if (written !== null) apply.mutate({ before: reply, written });
      }}
      onBack={onBack}
      pasteAmbiguous={pasteAmbiguous}
      pasteHeader={pasteHeader}
      // What a comma that could be either means, as the reader says with one press: the block
      // pasted is read again with it, or each typed cell holding such a comma takes it.
      onComma={(meaning) => {
        if (pastedText !== null) {
          keepPasted(pasted(pastedText.text, reply, pastedText.physical, meaning));
        } else {
          setTyped((held) => withComma(held, reply, meaning));
        }
        setFailed(null);
      }}
      onPaste={(text) => {
        setPastedText({ text, physical });
        keepPasted(pasted(text, reply, physical));
        setFailed(null);
        setTyped([]);
      }}
    />
  );
}
