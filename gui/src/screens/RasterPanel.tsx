import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError, getRaster, getRasterPlan, type RasterPlanRequest } from "../api/client";
import { useUpdating } from "../app/updating";
import { useDebounced } from "../app/useDebounced";
import { type RasterAction, RasterPanelView } from "../components/RasterPanelView";
import { panelShows } from "../lib/refusals";
import type { Route } from "../lib/route";
import { rasterRemovable, rasterSet, requestOf } from "../lib/shared";
import { rasterLabel } from "../lib/undo";
import { Banner } from "../ui/Banner";
import { Panel } from "../ui/Panel";
import { UpdatingNote } from "../ui/UpdatingNote";
import { type PlanRoute, useOffers, usePlanQuery } from "./useOffers";

interface Props {
  name: string;
  revision: number | undefined;
  stopped: boolean;
  onClose: () => void;
  /** Nothing in the open project declares the raster: the tab closes the panel, saying why. */
  onGone: () => void;
  /** Renamed or removed from this panel: the tab opens the new spelling's panel, or none. */
  onMoved: (name: string | undefined) => void;
  /** Following a use to the variable measured here, or to the component whose default this is,
   * without a reload. */
  onOpen: (route: Route) => void;
}

/** How this panel's plans are asked for (`useOffers`). */
const RASTER_PLANS: PlanRoute<RasterPlanRequest> = { key: "raster-plan", ask: getRasterPlan };

/** One of this panel's plans, asked for as `useOffers` asks its own: the tabs that ask a plan
 * outside the panel call this, so that the panel's Apply leaves it out of date as well. */
export function useRasterPlan(request: RasterPlanRequest | null, revision: number | undefined) {
  return usePlanQuery(RASTER_PLANS, request, revision);
}

/** One raster's panel: its event, cycle and description, the file declaring it, every shape
 * naming it - a definition measured in it or a component measuring everything it produces in it -
 * its findings, and a spelling to rename it to (spec 5.2). */
export function RasterPanel({ name, revision, stopped, onClose, onGone, onMoved, onOpen }: Props) {
  const updating = useUpdating();
  const reply = useQuery({
    queryKey: ["raster", name, revision],
    queryFn: () => getRaster(name),
    placeholderData: (previous) => previous,
  });
  // Set once this panel renamed or removed its raster: it is then gone because the reader asked,
  // and the panel moves on without the tab saying that it disappeared.
  const moving = useRef(false);
  // Spec 5.4: a raster renamed or removed from outside - or named by an address nothing declares,
  // such as an old bookmark - is gone, and its panel closes, the tab saying why. While a file does
  // not load the server cannot say that, and answers `unreadable` instead: the panel then stays,
  // naming the file, and shows the raster again once the file loads.
  const gone = reply.error instanceof ApiError && reply.error.code === "not-found";
  useEffect(() => {
    if (gone && !moving.current) onGone();
  }, [gone, onGone]);

  // What the reader has typed into the three fields, `undefined` until they do: each field then
  // reads the entry's own text.
  const [event, setEvent] = useState<string | undefined>(undefined);
  const [cycle, setCycle] = useState<string | undefined>(undefined);
  const [description, setDescription] = useState<string | undefined>(undefined);
  // The spelling chosen to rename the raster to, `null` until one is typed.
  const [to, setTo] = useState<string | null>(null);
  const [shown, setShown] = useState<RasterAction | null>(null);

  // What the panel shows of that answer (`panelShows`): a raster just added or renamed is refused
  // until its file is analysed again, and the panel says the findings are updating meanwhile.
  const answer = panelShows(reply, (shown) => shown.name, name, updating);
  const entry = answer.shown === "reply" ? answer.reply : undefined;
  const draftEvent = event !== undefined && event !== entry?.event ? event : null;
  const draftCycle = cycle !== undefined && cycle !== entry?.cycle ? cycle : null;
  const draftDescription =
    description !== undefined && description !== entry?.description ? description : null;
  // Named before the plans that ask for them, so that applying one can say what it was: the label
  // an undo of this edit will offer comes from the same request the preview was made from.
  //
  // `Record<RasterAction, …>` is what keeps `requests[action]` typed at the call sites below and
  // forces an entry for every action; the `satisfies` clause beside it is what ties each entry to
  // its own key, exactly as `SectionPanel.tsx`'s own does and for the measured reason it gives -
  // `Record` alone accepts `cycle`'s request under `event` just as readily, and nothing in this
  // repo executes a `.tsx` file under a gate. The three `set` arms are the ones that can swap
  // silently, `RasterAction` not being 1:1 with the request's own `action` - all three are `set`,
  // told apart by `key` alone - which is why it is the `key` literal each of them is pinned to
  // here. Each goes through `rasterSet`, which is what carries that one literal to the request and
  // to the quoting alike: an event quoted like a string is a refusal the reader did nothing to
  // earn, and a cycle sent bare is another. The event is read as every field reads a number
  // (`rasterSet`): text it refuses asks for nothing, and its sentence stands in the plan's place
  // (task 7's fix round 1, I1).
  const eventSet = draftEvent === null ? null : rasterSet(name, "event", draftEvent);
  const requests: Record<RasterAction, RasterPlanRequest | null> = {
    event: eventSet === null ? null : requestOf(eventSet),
    cycle: draftCycle === null ? null : requestOf(rasterSet(name, "cycle", draftCycle)),
    describe:
      draftDescription === null
        ? null
        : requestOf(rasterSet(name, "description", draftDescription)),
    rename: to === null ? null : { action: "rename", name, to },
    // Asked for only while nothing names the raster, which `rasterRemovable` is the one judge of:
    // a shape still naming it always refuses (`remove_entry`), and a control that would refuse the
    // instant it was pressed is a lying button. The last raster a file declares is asked for like
    // any other, since the file it leaves declaring nothing still loads.
    remove: entry !== undefined && rasterRemovable(entry.uses) ? { action: "remove", name } : null,
  } satisfies {
    event: (Extract<RasterPlanRequest, { action: "set" }> & { key: "event" }) | null;
    cycle: (Extract<RasterPlanRequest, { action: "set" }> & { key: "cycle" }) | null;
    describe: (Extract<RasterPlanRequest, { action: "set" }> & { key: "description" }) | null;
    rename: Extract<RasterPlanRequest, { action: "rename" }> | null;
    remove: Extract<RasterPlanRequest, { action: "remove" }> | null;
  };
  // Event, cycle, description and rename each commit on every keystroke - plain fields, every
  // one - so each is debounced on its own (spec §6): a field's first ask is immediate, and only
  // one asked of before waits. Remove is never typed into - it is offered outright once nothing
  // names the raster any longer - so `asked.remove` is `requests.remove` itself.
  const asked: Record<RasterAction, RasterPlanRequest | null> = {
    event: useDebounced(requests.event),
    cycle: useDebounced(requests.cycle),
    describe: useDebounced(requests.describe),
    rename: useDebounced(requests.rename),
    remove: requests.remove,
  };
  const { offer, apply, forget } = useOffers({
    route: RASTER_PLANS,
    requests,
    asked,
    revision,
    label: rasterLabel,
    // An Apply changes the raster's own entry or every shape naming it, the tab's rows and every
    // raster plan, whose fingerprints it spent.
    invalidate: ["shared", "raster", "raster-plan"],
    // Renamed, the raster is the new spelling now, and the tab opens its panel; removed, it is
    // gone as the reader asked. Neither is the raster disappearing that spec 5.4 has the tab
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
      if (applied && action === "event") setEvent(undefined);
      if (applied && action === "cycle") setCycle(undefined);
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
  if (entry === undefined) {
    return (
      <Panel title={name} onClose={onClose}>
        <p className="quiet">Reading {name}…</p>
      </Panel>
    );
  }
  return (
    <RasterPanelView
      reply={entry}
      updating={updating}
      event={event ?? entry.event}
      onEvent={(text) => {
        setEvent(text);
        forget();
      }}
      cycle={cycle ?? entry.cycle}
      onCycle={(text) => {
        setCycle(text);
        forget();
      }}
      description={description ?? entry.description}
      onDescription={(text) => {
        setDescription(text);
        forget();
      }}
      renameTo={to}
      onRenameTo={(next) => {
        setTo(next);
        forget();
      }}
      eventOffer={
        eventSet === null
          ? null
          : "refusal" in eventSet
            ? { plan: null, refusal: eventSet.refusal, pending: false }
            : offer("event")
      }
      cycleOffer={draftCycle === null ? null : offer("cycle")}
      describeOffer={draftDescription === null ? null : offer("describe")}
      renameOffer={to === null ? null : offer("rename")}
      removeOffer={requests.remove === null ? null : offer("remove")}
      shown={shown}
      onShown={setShown}
      onApply={(action) => apply.mutate(action)}
      onOpen={onOpen}
      busy={stopped || apply.isPending}
      onClose={onClose}
    />
  );
}
