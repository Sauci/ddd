import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError, getUnit, getUnitPlan, getUnits, type UnitPlanRequest } from "../api/client";
import { useUpdating } from "../app/updating";
import { useDebounced } from "../app/useDebounced";
import { type UnitAction, UnitPanelView } from "../components/UnitPanelView";
import { offers } from "../lib/projectUnits";
import { panelReads, panelShows } from "../lib/refusals";
import type { Route } from "../lib/route";
import { unsettled } from "../lib/typing";
import { unitLabel } from "../lib/undo";
import { Banner } from "../ui/Banner";
import { Panel } from "../ui/Panel";
import { UpdatingNote } from "../ui/UpdatingNote";
import { type PlanRoute, useOffers, usePlanQuery } from "./useOffers";

interface Props {
  name: string;
  revision: number | undefined;
  stopped: boolean;
  onClose: () => void;
  /** Nothing in the open project states or lists the unit: the tab closes the panel, saying why. */
  onGone: () => void;
  /** Renamed or removed from this panel: the tab opens the new spelling's panel, or none. */
  onMoved: (unit: string | undefined) => void;
  /** A place of the unit followed to its page. */
  onOpen: (route: Route) => void;
}

/** How this panel's plans are asked for (`useOffers`). */
const UNIT_PLANS: PlanRoute<UnitPlanRequest> = { key: "unit-plan", ask: getUnitPlan };

/** One of this panel's plans, asked for as `useOffers` asks its own: the tabs that ask a plan
 * outside the panel call this, so that the panel's Apply leaves it out of date as well. */
export function usePlan(request: UnitPlanRequest | null, revision: number | undefined) {
  return usePlanQuery(UNIT_PLANS, request, revision);
}

/** One unit's panel: where it is stated, its vocabulary entry, and a spelling to rename it to. */
export function UnitPanel({ name, revision, stopped, onClose, onGone, onMoved, onOpen }: Props) {
  const updating = useUpdating();
  const reply = useQuery({
    queryKey: ["unit", name, revision],
    queryFn: () => getUnit(name),
    placeholderData: (previous) => previous,
  });
  const units = useQuery({
    queryKey: ["units", revision],
    queryFn: () => getUnits(),
    placeholderData: (previous) => previous,
  });
  // What the panel shows of that answer (`panelShows`): a unit just renamed to this spelling is
  // refused until the rename is analysed, and the panel says the findings are updating meanwhile.
  // Its read of the units failed with nothing to draw from, it says why (`panelReads`).
  const answer = panelReads(
    panelShows(reply, (shown) => shown.unit, name, updating),
    units,
  );
  const shownReply = answer.shown === "reply" ? answer.reply : undefined;
  // Set once this panel renamed or removed its unit: the unit is then gone because the reader
  // asked, and the panel moves on without the tab saying that it disappeared.
  const moving = useRef(false);
  // Spec 5.4: a unit renamed or removed from outside - or named by an address nothing states or
  // lists, such as an old bookmark - is gone, and its panel closes, the tab saying why. While a
  // file does not load the server cannot say that, and answers `unreadable` instead: the panel
  // then stays, naming the file, and shows the unit again once the file loads.
  const gone = reply.error instanceof ApiError && reply.error.code === "not-found";
  useEffect(() => {
    if (gone && !moving.current) onGone();
  }, [gone, onGone]);

  // What the reader types into the Description field, `undefined` until they do: the field then
  // reads the vocabulary's description.
  const [description, setDescription] = useState<string | undefined>(undefined);
  // The spelling chosen to rename the unit to, `null` until one is; and what is being typed into
  // the picker, `undefined` whenever its list is closed - the field then reads the spelling
  // chosen, else the unit's own, as part 1's picker reads the unit settled on.
  const [to, setTo] = useState<string | null>(null);
  const [typed, setTyped] = useState<string | undefined>(undefined);
  const [shown, setShown] = useState<UnitAction | null>(null);
  // What the filter of the places holds: this unit's, the panel being drawn anew for another.
  const [places, setPlaces] = useState("");

  const row = units.data?.units.find((entry) => entry.unit === name);
  const offered =
    row === undefined || units.data === undefined
      ? null
      : offers(row, units.data.vocabulary !== null);
  const draft =
    description !== undefined && description !== (row?.description ?? "") ? description : null;
  // Named before the plans that ask for them, so that applying one can say what it was: the
  // label an undo of this edit will offer comes from the same request the preview was made
  // from, rather than from a second reading of the panel's state.
  const requests: Record<UnitAction, UnitPlanRequest | null> = {
    describe:
      offered?.describe && draft !== null
        ? { action: "describe", unit: name, description: draft }
        : null,
    add: offered?.add ? { action: "add", unit: name } : null,
    remove: offered?.remove ? { action: "remove", unit: name } : null,
    rename: to === null ? null : { action: "rename", unit: name, to },
  };
  // Description is the one field here typed into directly (a plain field, committing on every
  // keystroke), so it is the one debounced (spec §6): a panel's first ask of it is immediate, and
  // only a later one waits. Add and remove are never typed into - `offers` offers each outright
  // once the unit's own state says so - and the rename picker commits only on a spelling picked
  // or typed and confirmed with Enter (`UnitPanelView`'s own `UnitPicker`), never on a keystroke
  // of its own: `to` only ever holds a whole, deliberate choice, so there is no keystroke for any
  // of the three to wait on, and `asked`'s own entries for them are `requests`' outright.
  const asked: Record<UnitAction, UnitPlanRequest | null> = {
    describe: useDebounced(requests.describe),
    add: requests.add,
    remove: requests.remove,
    rename: requests.rename,
  };
  const { offer, apply, forget } = useOffers({
    route: UNIT_PLANS,
    requests,
    asked,
    revision,
    label: unitLabel,
    // An Apply changes the unit's places, the tab's rows and every plan, whose fingerprints the
    // edit spent.
    invalidate: ["unit", "units", "unit-plan"],
    // Renamed, the unit is the new spelling now, and the tab opens its panel; removed, it is
    // gone as the reader asked. Neither is the unit disappearing that spec 5.4 has the tab
    // announce.
    onApplied: (action) => {
      setShown(null);
      if (action === "rename" && to !== null) {
        moving.current = true;
        onMoved(to);
      } else if (action === "remove") {
        moving.current = true;
        onMoved(undefined);
      }
    },
    // A field saved is let go only once the invalidations have answered, so it goes from what was
    // typed straight to the entry's new text, and never back through the old one.
    onSettled: (action, applied) => {
      if (applied && action === "describe") setDescription(undefined);
    },
  });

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
  if (shownReply === undefined || units.data === undefined || row === undefined) {
    return (
      <Panel title={name} onClose={onClose}>
        <p className="quiet">Reading {name}…</p>
      </Panel>
    );
  }
  return (
    <UnitPanelView
      unit={row}
      reply={shownReply}
      units={units.data}
      updating={updating}
      placesFilter={places}
      onPlacesFilter={setPlaces}
      description={description ?? row.description ?? ""}
      onDescription={(text) => {
        setDescription(text);
        forget();
      }}
      typed={typed ?? to ?? name}
      // Never the spelling chosen: opening the picker on it must still list everything.
      narrow={typed ?? ""}
      onTyped={setTyped}
      onChosen={(chosen) => {
        // The unit's own spelling renames nothing: choosing it goes back to no rename at all.
        setTo(chosen === name ? null : chosen);
        setTyped(undefined);
        forget();
      }}
      onPickerClosed={() => setTyped(undefined)}
      // Text typed into the picker and left there is no spelling chosen yet (decision 15.3).
      unsettled={unsettled(typed, to ?? name)}
      to={to}
      // Nothing is said of a description left as it is: `offer("describe")` already draws
      // nothing once `requests.describe` is `null` (`planShown` answers `plan: null`), so this
      // `null` is not load-bearing for what is drawn - kept for the same reason `ConstantPanel`'s
      // own `valueOffer`/`describeOffer` are gated on their own draft, so a reader of either file
      // finds the same shape.
      describing={draft === null ? null : offer("describe")}
      adding={offer("add")}
      removing={offer("remove")}
      renaming={offer("rename")}
      shown={shown}
      onShown={setShown}
      onApply={(action) => apply.mutate(action)}
      busy={stopped || apply.isPending}
      onClose={onClose}
      onOpen={onOpen}
    />
  );
}
