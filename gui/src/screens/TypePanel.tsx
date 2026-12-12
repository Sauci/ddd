import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { getType, getTypePlan, getUnits, type TypePlanRequest } from "../api/client";
import { TypePanelView } from "../components/TypePanelView";
import { useUpdating } from "../hooks/updating";
import { useDebounced } from "../hooks/useDebounced";
import { planning } from "../lib/plans";
import { activeWrite, descriptionDraft, type TypeWrite } from "../lib/projectTypes";
import { isGone, panelReads, panelShows } from "../lib/refusals";
import type { Route } from "../lib/route";
import { unsettled } from "../lib/typing";
import { typeLabel } from "../lib/undo";
import { textOf, unitLabel } from "../lib/units";
import {
  keySettling,
  limitsOf,
  settleAsk,
  settledLabel,
  shortValue,
  typeDatatype,
} from "../lib/variableKeys";
import { Banner } from "../ui/Banner";
import { Panel } from "../ui/Panel";
import { UpdatingNote } from "../ui/UpdatingNote";
import { type PlanRoute, useOffers, usePlanQuery } from "./useOffers";

interface Props {
  name: string;
  revision: number | undefined;
  stopped: boolean;
  onClose: () => void;
  /** Nothing in the open project declares the type: the tab closes the panel, saying why. */
  onGone: () => void;
  /** Renamed from this panel: the tab opens the new spelling's panel. */
  onMoved: (name: string) => void;
  /** Following a use, a member's type or a finding, without a reload. */
  onOpen: (route: Route) => void;
}

/** How this panel's plans are asked for (`useOffers`). */
const TYPE_PLANS: PlanRoute<TypePlanRequest> = { key: "type-plan", ask: getTypePlan, retry: false };

/** One of this panel's plans, asked for as `useOffers` asks its own: the tabs that ask a plan
 * outside the panel call this, so that the panel's Apply leaves it out of date as well. */
export function usePlan(request: TypePlanRequest | null, revision: number | undefined) {
  return usePlanQuery(TYPE_PLANS, request, revision);
}

/** What the chooser's field reads for a key's value while nothing is being typed: the unit
 * picker's own label for `unit`, else `variableKeys.shortValue`'s - mirroring
 * `variableKeys.labelOfRaw` without a `VariableReply` to call it through, since a type's own
 * value needs none. */
function fieldLabel(editor: string | undefined, key: string, raw: string | null): string {
  if (editor === "unit") return unitLabel(textOf(raw ?? undefined));
  return raw === null ? "state nothing" : shortValue(key, raw);
}

/** One type's panel: what it fixes, where it is used, its members, and a spelling to rename it
 * to (spec 5.2). */
export function TypePanel({ name, revision, stopped, onClose, onGone, onMoved, onOpen }: Props) {
  const updating = useUpdating();
  const reply = useQuery({
    queryKey: ["type", name, revision],
    queryFn: () => getType(name),
    placeholderData: (previous) => previous,
  });
  const units = useQuery({
    queryKey: ["units", revision],
    queryFn: () => getUnits(),
    placeholderData: (previous) => previous,
  });
  // Set once this panel renamed its type: the type is then gone under its old name because the
  // reader asked, and the panel moves on to the new one without the tab saying it disappeared.
  const moving = useRef(false);
  // Spec 5.4: a type renamed or removed from outside - or named by an address nothing declares,
  // such as an old bookmark - is gone, and its panel closes, the tab saying why. While a file
  // does not load the server cannot say that, and answers `unreadable` instead: the panel then
  // stays, naming the file, and shows the type again once the file loads.
  const gone = isGone(reply.error);
  useEffect(() => {
    if (gone && !moving.current) onGone();
  }, [gone, onGone]);

  // Which row of "What it fixes" is open, `undefined` while none is.
  const [selected, setSelected] = useState<string | undefined>(undefined);
  // What is being typed into its field, `undefined` whenever the list is closed.
  const [typed, setTyped] = useState<string | undefined>(undefined);
  // The raw value chosen from the list for `selected`, `undefined` until the reader picks one.
  const [chosen, setChosen] = useState<string | null | undefined>(undefined);
  // The two fields of a range, touched, while `selected` is `limits` - the same tri-state
  // `chosen` is for every other key: `undefined` until the reader edits one.
  const [edited, setEdited] = useState<{ min: string; max: string } | undefined>(undefined);
  // Whether `edited`'s own value came from typing into Min or Max, rather than a pick from the
  // list: `onChosen` below writes `edited` too, for a range picked outright or "state nothing"
  // chosen, so `edited !== undefined` alone cannot tell a pick from typing (fix round 2's own
  // finding - that read every limits pick as typing, and waited `PLAN_DELAY_MS` for one that
  // should go through at once, the same as every other pick on this screen already does). Reset
  // wherever `edited` itself is, so it never outlives the row it was made for.
  const [typedLimits, setTypedLimits] = useState(false);
  // What the reader types into the Description field, `undefined` until they do: the field then
  // reads the type's own description.
  const [description, setDescription] = useState<string | undefined>(undefined);
  // The spelling chosen to rename the type to, `null` until one is typed.
  const [renameTo, setRenameTo] = useState<string | null>(null);
  const [changesShown, setChangesShown] = useState(false);

  // What the panel shows of that answer (`panelShows`): a type just renamed to this spelling is
  // refused until the rename is analysed, and the panel says the findings are updating meanwhile.
  // Its read of the units failed with nothing to draw from, it says why (`panelReads`).
  const answer = panelReads(
    panelShows(reply, (shown) => shown.name, name, updating),
    units,
  );
  const type = answer.shown === "reply" ? answer.reply : undefined;
  const offer = type?.keys.find((entry) => entry.key === selected);
  // The range is read by the datatype the type fixes (`typeDatatype`), as a variable's by its own.
  const datatype = typeDatatype(type?.keys ?? []);
  // What the two fields hold, what the chooser would settle on, what is wrong with that and what
  // Apply would write, by the rule a variable's panel reads its own by (`keySettling`). Two empty
  // fields are "state nothing", which removes the key; anything else that is not a range is
  // nothing to plan for: while it is broken nothing is asked (`settleAsk`, which gates
  // `VariablePanel`'s settle query too), and the same sentence stands under the chooser. Judged
  // on what the fields show, the type's own range among it: one whose bound the page cannot hold
  // is no range to send either, rather than a removal of the key.
  const {
    range,
    chosen: chosenRaw,
    broken,
    target,
  } = keySettling(type?.keys ?? [], selected, chosen, edited, datatype);
  const asks = settleAsk(selected, { broken, target });
  // What the reader has changed the description away from, `null` while it reads the type's own -
  // the third write path, with no marker of its own the way `selected`/`renameTo` are.
  const draft = descriptionDraft(description, type?.description);

  // Named once, so that whichever of the three is applied posts the very request its preview was
  // asked for, and the label an undo offers reads that same request too (part 5's Task 4, as
  // `UnitPanel` keeps it).
  const requests: Record<TypeWrite, TypePlanRequest | null> = {
    key: asks === null ? null : { action: "set", name, key: asks.selected, raw: asks.target },
    describe:
      draft === null
        ? null
        : { action: "set", name, key: "description", raw: JSON.stringify(draft) },
    rename: renameTo === null ? null : { action: "rename", name, to: renameTo },
  };
  // `describe` and `rename` are plain fields, committing - and so debounced - on every keystroke.
  // `key`'s own chooser commits discretely - a pick, or typed text confirmed with Enter - except
  // while its `limits` editor is open: there, the two fields write `edited` on every keystroke
  // the same way `describe`'s and `rename`'s always do. `typedLimits` says which this one is
  // (fix round 2: `selected` and `chosen`/`edited` alone cannot - a pick, including the first
  // moment a `limits` row opens and reads its starting range, takes effect at once; only typing
  // into Min or Max waits).
  const asked: Record<TypeWrite, TypePlanRequest | null> = {
    key: useDebounced(requests.key, typedLimits),
    describe: useDebounced(requests.describe),
    rename: useDebounced(requests.rename),
  };
  const {
    offer: offerOf,
    apply,
    forget,
  } = useOffers({
    route: TYPE_PLANS,
    requests,
    asked,
    revision,
    label: typeLabel,
    // An Apply changes the type's own entry, every place naming it, the tab's rows and every plan,
    // whose fingerprints the edit spent.
    invalidate: ["type", "types", "type-plan"],
    // Renamed, the type is the new spelling now, and the tab opens its panel - not the type
    // disappearing that spec 5.4 has the tab announce.
    onApplied: (kind) => {
      setChangesShown(false);
      if (kind === "rename" && renameTo !== null) {
        moving.current = true;
        onMoved(renameTo);
      }
    },
    // The description saved is let go only once the invalidations have answered, so that the field
    // goes from what was typed straight to the type's new description, and never back through the
    // old one.
    onSettled: (kind, applied) => {
      if (applied && kind === "describe") setDescription(undefined);
    },
  });
  // The panel shows one preview at a time, of the write `activeWrite` picks. Two can be under way
  // at once: `onRenameTo` and `onDescription` below each clear the other two as they dirty their
  // own, but `onSelect` clears neither, so a name or a description typed before a row is opened
  // is kept behind the row, and previewed again once it is closed. A row closed, or a field typed
  // back to the type's own, clears nothing else.
  const active = activeWrite(selected, renameTo, draft !== null);
  // The active path's plan to draw, why its own fetch was refused if it was, and whether it may
  // still change - `planShown`'s own, `lib/typing.ts` (review fix round 1, Important 1): all
  // three held back while the debounced request has not caught up with what the fields now say,
  // or while the answer is an earlier request's, kept as a placeholder while this one loads -
  // `planShown` never trusts one - never a plan, nor its own fetch refusal, for text the reader
  // has since typed past. This panel has no separate `pending` flag of its own (unlike
  // `UnitPanel`'s `Offer`):
  // `TypePanelView`'s own gate (`pending && preview !== null`) draws neither a consequence nor an
  // Apply once `preview` below is `null` - its plan pending, or none asked for - and says
  // `PLANNING` in their place while the plan is on its way (`planning`, lib/plans.ts). What it
  // offers beside a refusal is the one rule every panel follows (`offerShown`): a refusal of the
  // path's Apply said over the plan asked again, and nothing to apply beside its plan's own.
  const shown = active === null ? { plan: null, refusal: null, pending: false } : offerOf(active);
  // What the chooser's field reads while nothing is being typed (`settledLabel`, the rule a
  // variable's panel reads its own by), and whether what is typed is not that: text typed and left
  // is no choice yet (decision 15.3), so while it stands no plan is drawn for the value before it
  // and Apply is withheld.
  const shownLabel = settledLabel(selected, broken, target, chosenRaw, (key, raw) =>
    fieldLabel(offer?.editor, key, raw),
  );
  const unsettledText = unsettled(typed, shownLabel);

  if (gone) return null;
  if (answer.shown === "refusal") {
    return (
      <Panel title={name} onClose={onClose}>
        <Banner tone="error">{answer.refusal}</Banner>
      </Panel>
    );
  }
  if (answer.shown === "updating") {
    return (
      <Panel title={name} onClose={onClose}>
        <UpdatingNote updating />
      </Panel>
    );
  }
  if (type === undefined || units.data === undefined) {
    return (
      <Panel title={name} onClose={onClose}>
        <p className="quiet">Reading {name}…</p>
      </Panel>
    );
  }
  return (
    <TypePanelView
      type={type}
      updating={updating}
      units={units.data}
      selected={selected}
      onSelect={(key) => {
        setSelected(key);
        setTyped(undefined);
        setChosen(undefined);
        setEdited(undefined);
        setTypedLimits(false);
        setChangesShown(false);
        forget();
        // The panel shows one preview at a time: selecting a row dirties this path, so whichever
        // of the other two was previewed stops being previewed, though it is kept - a deselection
        // (key undefined) is the opposite, ending this path, and must touch neither.
      }}
      typed={typed ?? shownLabel}
      unsettled={unsettledText}
      // Never the target: opening the list on the value already chosen must still list
      // everything, not just the entries that happen to contain it (spec 5.3, as `VariablePanel`
      // narrows too).
      narrow={typed ?? ""}
      onTyped={setTyped}
      onChosen={(raw) => {
        setChosen(raw);
        setTyped(undefined);
        forget();
        // A range chosen from the list - in play, or "state nothing", which empties the two
        // fields - is settled on by writing it into them, since they are what is applied. It is
        // the reader's own choice, so it counts as an edit of the fields - a picked one, not a
        // typed one: `typedLimits` stays `false`, so this takes effect at once, the same as
        // every other pick here.
        if (selected === "limits") {
          setEdited(limitsOf(raw));
          setTypedLimits(false);
        }
      }}
      onPickerClosed={() => setTyped(undefined)}
      range={range}
      onRange={(next) => {
        setEdited(next);
        setTypedLimits(true);
        setTyped(undefined);
        forget();
      }}
      note={broken ?? undefined}
      description={description ?? type.description}
      onDescription={(text) => {
        setDescription(text);
        forget();
        // Only on the keystroke that actually starts dirtying this path - checking what was
        // pending *before* this key, the same as the plans read `selected`/`renameTo` from the
        // render this handler closes over - so continuing to type does not repeatedly clear a
        // "Show changes" the reader opened for this same, still-active preview.
        if (text !== type.description && (selected !== undefined || renameTo !== null)) {
          setSelected(undefined);
          setTyped(undefined);
          setChosen(undefined);
          setEdited(undefined);
          setTypedLimits(false);
          setRenameTo(null);
          setChangesShown(false);
        }
      }}
      renameTo={renameTo}
      onRenameTo={(to) => {
        setRenameTo(to);
        forget();
        // Same as above, the other way around: typing a rename away from the type's own name
        // dirties this path, once, the first time it does.
        if (to !== null && (selected !== undefined || draft !== null)) {
          setSelected(undefined);
          setTyped(undefined);
          setChosen(undefined);
          setEdited(undefined);
          setTypedLimits(false);
          setDescription(undefined);
          setChangesShown(false);
        }
      }}
      preview={unsettledText ? null : shown.plan}
      // Said while that plan is on its way, as long as nothing is said in its place instead.
      planning={!unsettledText && planning(shown)}
      changesShown={changesShown}
      onChangesShown={setChangesShown}
      onApply={() => {
        if (active !== null) apply.mutate(active);
      }}
      onOpen={onOpen}
      refusal={active === null || unsettledText ? null : shown.refusal}
      busy={stopped || apply.isPending}
      onClose={onClose}
    />
  );
}
