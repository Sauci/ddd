import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError, type ConstantPlanRequest, getConstant, getConstantPlan } from "../api/client";
import { useUpdating } from "../app/updating";
import { useDebounced } from "../app/useDebounced";
import { type ConstantAction, ConstantPanelView } from "../components/ConstantPanelView";
import { panelShows } from "../lib/refusals";
import type { Route } from "../lib/route";
import { constantDescription, constantValue } from "../lib/shared";
import { constantLabel } from "../lib/undo";
import { Banner } from "../ui/Banner";
import { Panel } from "../ui/Panel";
import { UpdatingNote } from "../ui/UpdatingNote";
import { type PlanRoute, useOffers, usePlanQuery } from "./useOffers";

interface Props {
  name: string;
  revision: number | undefined;
  stopped: boolean;
  onClose: () => void;
  /** Nothing in the open project declares the constant: the tab closes the panel, saying why. */
  onGone: () => void;
  /** Renamed or removed from this panel: the tab opens the new spelling's panel, or none. */
  onMoved: (name: string | undefined) => void;
  /** Following a use's variable, a member's type, or the component declaring the constant inline,
   * without a reload. */
  onOpen: (route: Route) => void;
}

/** How this panel's plans are asked for (`useOffers`). */
const CONSTANT_PLANS: PlanRoute<ConstantPlanRequest> = {
  key: "constant-plan",
  ask: getConstantPlan,
};

/** One of this panel's plans, asked for as `useOffers` asks its own: the tabs that ask a plan
 * outside the panel call this, so that the panel's Apply leaves it out of date as well. */
export function useConstantPlan(request: ConstantPlanRequest | null, revision: number | undefined) {
  return usePlanQuery(CONSTANT_PLANS, request, revision);
}

/** One constant's panel: its value and description, where it is declared, every shape naming it,
 * its findings, and a spelling to rename it to (spec 5.2). */
export function ConstantPanel({
  name,
  revision,
  stopped,
  onClose,
  onGone,
  onMoved,
  onOpen,
}: Props) {
  const updating = useUpdating();
  const reply = useQuery({
    queryKey: ["constant", name, revision],
    queryFn: () => getConstant(name),
    placeholderData: (previous) => previous,
  });
  // Set once this panel renamed or removed its constant: it is then gone because the reader
  // asked, and the panel moves on without the tab saying that it disappeared.
  const moving = useRef(false);
  // Spec 5.4: a constant renamed or removed from outside - or named by an address nothing
  // declares, such as an old bookmark - is gone, and its panel closes, the tab saying why. While
  // a file does not load the server cannot say that, and answers `unreadable` instead: the panel
  // then stays, naming the file, and shows the constant again once the file loads.
  const gone = reply.error instanceof ApiError && reply.error.code === "not-found";
  useEffect(() => {
    if (gone && !moving.current) onGone();
  }, [gone, onGone]);

  // What the reader types into Value and Description, `undefined` until they do: each field then
  // reads the entry's own text.
  const [value, setValue] = useState<string | undefined>(undefined);
  const [description, setDescription] = useState<string | undefined>(undefined);
  // The spelling chosen to rename the constant to, `null` until one is typed.
  const [to, setTo] = useState<string | null>(null);
  const [shown, setShown] = useState<ConstantAction | null>(null);

  // What the panel shows of that answer (`panelShows`): a constant just added or renamed is refused
  // until its file is analysed again, and the panel says the findings are updating meanwhile.
  const answer = panelShows(reply, (shown) => shown.name, name, updating);
  const entry = answer.shown === "reply" ? answer.reply : undefined;
  const draftValue = value !== undefined && value !== entry?.value ? value : null;
  // The value typed, read as every field reads a number (`constantValue`): the json it travels
  // as, or the sentence it is refused with, for which nothing is asked of the server.
  const valueRead = draftValue === null ? null : constantValue(draftValue);
  const draftDescription =
    description !== undefined && description !== entry?.description ? description : null;
  // Named before the plans that ask for them, so that applying one can say what it was: the
  // label an undo of this edit will offer comes from the same request the preview was made
  // from, rather than from a second reading of the panel's state.
  //
  // `Record<ConstantAction, …>` is what keeps `requests[action]` typed at the call sites below
  // and forces an entry for every action; the `satisfies` clause beside it is what ties each
  // entry to its own key, as `App.tsx`'s `BARE_ROUTES` ties each route to the view naming it.
  // `Record` alone accepts `describe`'s request under `value` just as readily: swapping those two
  // entries compiles, lints and leaves all 436 vitest tests green - measured - because nothing in
  // this repo executes a `.tsx` file under the gate, and the panel then applies a description
  // change when the Value field is saved and labels the undo "the description of X". The two
  // `set` arms are the ones that can swap silently, `ConstantAction` not being 1:1 with the
  // request's own `action`: both are `set`, told apart by `key` alone, which is why it is the
  // `key` literal each of them is pinned to here.
  const requests: Record<ConstantAction, ConstantPlanRequest | null> = {
    value:
      valueRead === null || "refusal" in valueRead
        ? null
        : { action: "set", name, key: "value", raw: valueRead.raw },
    describe: draftDescription === null ? null : constantDescription(name, draftDescription),
    rename: to === null ? null : { action: "rename", name, to },
    // Asked for only while nothing names the constant: a shape still naming it always refuses
    // (design §4.5), and a control that would refuse the instant it was pressed is a lying button
    // (`ComponentPage.tsx`'s own rule for a shape cell that cannot open). `ConstantPanelView`
    // reads `reply.uses.length` itself to say why in words instead, so the reader is never left
    // looking at a control - or a gap where one might have been - with no explanation either way.
    remove: entry !== undefined && entry.uses.length === 0 ? { action: "remove", name } : null,
  } satisfies {
    value: (Extract<ConstantPlanRequest, { action: "set" }> & { key: "value" }) | null;
    describe: (Extract<ConstantPlanRequest, { action: "set" }> & { key: "description" }) | null;
    rename: Extract<ConstantPlanRequest, { action: "rename" }> | null;
    remove: Extract<ConstantPlanRequest, { action: "remove" }> | null;
  };
  // Value, description and rename each commit on every keystroke - plain fields, rename's with
  // no chooser of its own - so each is debounced on its own (spec §6): a panel's first ask of a
  // field is immediate, and only a field asked of before waits. Remove is never typed into - it
  // is offered outright once there is nothing left naming the constant - so there is no keystroke
  // for it to wait on, and `asked.remove` is `requests.remove` itself, asked for as soon as it is
  // offered.
  const asked: Record<ConstantAction, ConstantPlanRequest | null> = {
    value: useDebounced(requests.value),
    describe: useDebounced(requests.describe),
    rename: useDebounced(requests.rename),
    remove: requests.remove,
  };
  const { offer, apply, forget } = useOffers({
    route: CONSTANT_PLANS,
    requests,
    asked,
    revision,
    label: constantLabel,
    // An Apply changes the constant's own entry or every place naming it, the tab's rows and every
    // plan, whose fingerprints it spent.
    invalidate: ["shared", "constant", "constant-plan"],
    // Renamed, the constant is the new spelling now, and the tab opens its panel; removed, it is
    // gone as the reader asked. Neither is the constant disappearing that spec 5.4 has the tab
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
      if (applied && action === "value") setValue(undefined);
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
    <ConstantPanelView
      reply={entry}
      updating={updating}
      value={value ?? entry.value}
      onValue={(text) => {
        setValue(text);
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
      valueOffer={
        valueRead === null
          ? null
          : "refusal" in valueRead
            ? { plan: null, refusal: valueRead.refusal, pending: false }
            : offer("value")
      }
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
