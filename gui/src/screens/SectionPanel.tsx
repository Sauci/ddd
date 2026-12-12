import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError, getSection, getSectionPlan, type SectionPlanRequest } from "../api/client";
import { useUpdating } from "../app/updating";
import { useDebounced } from "../app/useDebounced";
import { type SectionAction, SectionPanelView } from "../components/SectionPanelView";
import { panelShows } from "../lib/refusals";
import type { Route } from "../lib/route";
import { requestOf, sectionSet } from "../lib/shared";
import { sectionLabel } from "../lib/undo";
import { Banner } from "../ui/Banner";
import { Panel } from "../ui/Panel";
import { UpdatingNote } from "../ui/UpdatingNote";
import { type PlanRoute, useOffers, usePlanQuery } from "./useOffers";

interface Props {
  name: string;
  revision: number | undefined;
  stopped: boolean;
  onClose: () => void;
  /** Nothing in the open project declares the section: the tab closes the panel, saying why. */
  onGone: () => void;
  /** Renamed or removed from this panel: the tab opens the new spelling's panel, or none. */
  onMoved: (name: string | undefined) => void;
  /** Following a definition to the variable placing its data here, without a reload. */
  onOpen: (route: Route) => void;
}

/** How this panel's plans are asked for (`useOffers`). */
const SECTION_PLANS: PlanRoute<SectionPlanRequest> = { key: "section-plan", ask: getSectionPlan };

/** One of this panel's plans, asked for as `useOffers` asks its own: the tabs that ask a plan
 * outside the panel call this, so that the panel's Apply leaves it out of date as well. */
export function useSectionPlan(request: SectionPlanRequest | null, revision: number | undefined) {
  return usePlanQuery(SECTION_PLANS, request, revision);
}

/** One section's panel: its access, alignment and description, the file declaring it, every
 * definition placing data in it, its findings, and a spelling to rename it to (spec 5.2). */
export function SectionPanel({ name, revision, stopped, onClose, onGone, onMoved, onOpen }: Props) {
  const updating = useUpdating();
  const reply = useQuery({
    queryKey: ["section", name, revision],
    queryFn: () => getSection(name),
    placeholderData: (previous) => previous,
  });
  // Set once this panel renamed or removed its section: it is then gone because the reader asked,
  // and the panel moves on without the tab saying that it disappeared.
  const moving = useRef(false);
  // Spec 5.4: a section renamed or removed from outside - or named by an address nothing
  // declares, such as an old bookmark - is gone, and its panel closes, the tab saying why. While
  // a file does not load the server cannot say that, and answers `unreadable` instead: the panel
  // then stays, naming the file, and shows the section again once the file loads.
  const gone = reply.error instanceof ApiError && reply.error.code === "not-found";
  useEffect(() => {
    if (gone && !moving.current) onGone();
  }, [gone, onGone]);

  // What the reader has chosen or typed into the three fields, `undefined` until they do: each
  // field then reads the entry's own text.
  const [access, setAccess] = useState<string | undefined>(undefined);
  // Which kind of change `access` last held, a pick or typing - never inferred from the value
  // itself, which both can leave in the very same shape (Ruling T12-3).
  const [typedAccess, setTypedAccess] = useState(true);
  const [alignment, setAlignment] = useState<string | undefined>(undefined);
  const [description, setDescription] = useState<string | undefined>(undefined);
  // The spelling chosen to rename the section to, `null` until one is typed.
  const [to, setTo] = useState<string | null>(null);
  const [shown, setShown] = useState<SectionAction | null>(null);

  // What the panel shows of that answer (`panelShows`): a section just added or renamed is refused
  // until its file is analysed again, and the panel says the findings are updating meanwhile.
  const answer = panelShows(reply, (shown) => shown.name, name, updating);
  const entry = answer.shown === "reply" ? answer.reply : undefined;
  const draftAccess = access !== undefined && access !== entry?.access ? access : null;
  const draftAlignment =
    alignment !== undefined && alignment !== entry?.alignment ? alignment : null;
  const draftDescription =
    description !== undefined && description !== entry?.description ? description : null;
  // Named before the plans that ask for them, so that applying one can say what it was: the label
  // an undo of this edit will offer comes from the same request the preview was made from.
  //
  // `Record<SectionAction, …>` is what keeps `requests[action]` typed at the call sites below and
  // forces an entry for every action; the `satisfies` clause beside it is what ties each entry to
  // its own key. `Record` alone accepts `describe`'s request under `access` just as readily, and
  // nothing in this repo executes a `.tsx` file under a gate: the panel would then write a
  // description where the Access field was saved, and label the undo "the description of X". The
  // three `set` arms are the ones that can swap silently, `SectionAction` not being 1:1 with the
  // request's own `action` - all three are `set`, told apart by `key` alone - which is why it is
  // the `key` literal each of them is pinned to here. Each goes through `sectionSet`, which is
  // what carries that one literal to the request and to the quoting alike: a key spelled twice
  // here could be spelled differently twice, and an alignment quoted like a string is a refusal
  // the reader did nothing to earn (fix round 1). The alignment is read as every field reads a
  // number (`sectionSet`): text it refuses asks for nothing, and its sentence stands in the plan's
  // place (task 7's fix round 1, I1).
  const alignmentSet =
    draftAlignment === null ? null : sectionSet(name, "alignment", draftAlignment);
  const requests: Record<SectionAction, SectionPlanRequest | null> = {
    access: draftAccess === null ? null : requestOf(sectionSet(name, "access", draftAccess)),
    alignment: alignmentSet === null ? null : requestOf(alignmentSet),
    describe:
      draftDescription === null
        ? null
        : requestOf(sectionSet(name, "description", draftDescription)),
    rename: to === null ? null : { action: "rename", name, to },
    // Asked for only while nothing places its data in the section: a definition still naming it
    // always refuses (design §4.5), and a control that would refuse the instant it was pressed is
    // a lying button. The last section a file declares is asked for like any other, since the
    // file it leaves declaring nothing still loads.
    remove: entry !== undefined && entry.uses.length === 0 ? { action: "remove", name } : null,
  } satisfies {
    access: (Extract<SectionPlanRequest, { action: "set" }> & { key: "access" }) | null;
    alignment: (Extract<SectionPlanRequest, { action: "set" }> & { key: "alignment" }) | null;
    describe: (Extract<SectionPlanRequest, { action: "set" }> & { key: "description" }) | null;
    rename: Extract<SectionPlanRequest, { action: "rename" }> | null;
    remove: Extract<SectionPlanRequest, { action: "remove" }> | null;
  };
  // Alignment, description and rename are always typed, and each is debounced on its own (spec
  // §6): a field's first ask is immediate, and only one asked of before waits. Access is typed
  // just as readily, through its own chooser, but a pick of it takes effect at once instead
  // (Ruling T12-3) - `typedAccess` says which the latest change was. Remove is never typed into
  // - it is offered outright once nothing places data in the section any longer - so
  // `asked.remove` is `requests.remove` itself.
  const asked: Record<SectionAction, SectionPlanRequest | null> = {
    access: useDebounced(requests.access, typedAccess),
    alignment: useDebounced(requests.alignment),
    describe: useDebounced(requests.describe),
    rename: useDebounced(requests.rename),
    remove: requests.remove,
  };
  const { offer, apply, forget } = useOffers({
    route: SECTION_PLANS,
    requests,
    asked,
    revision,
    label: sectionLabel,
    // An Apply changes the section's own entry or every definition naming it, the tab's rows and
    // every section plan, whose fingerprints it spent.
    invalidate: ["shared", "section", "section-plan"],
    // Renamed, the section is the new spelling now, and the tab opens its panel; removed, it is
    // gone as the reader asked. Neither is the section disappearing that spec 5.4 has the tab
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
      if (applied && action === "access") setAccess(undefined);
      if (applied && action === "alignment") setAlignment(undefined);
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
    <SectionPanelView
      reply={entry}
      updating={updating}
      access={access ?? entry.access}
      onAccess={(text) => {
        setAccess(text);
        setTypedAccess(true);
        forget();
      }}
      onAccessPicked={(text) => {
        setAccess(text);
        setTypedAccess(false);
        forget();
      }}
      alignment={alignment ?? entry.alignment}
      onAlignment={(text) => {
        setAlignment(text);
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
      accessOffer={draftAccess === null ? null : offer("access")}
      alignmentOffer={
        alignmentSet === null
          ? null
          : "refusal" in alignmentSet
            ? { plan: null, refusal: alignmentSet.refusal, pending: false }
            : offer("alignment")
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
