import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { getUnits } from "../api/client";
import type { State } from "../api/types";
import { AdoptBannerView, AdoptPanelView } from "../components/AdoptBannerView";
import { UnitsTableView } from "../components/UnitsTableView";
import { useKept } from "../hooks/useKept";
import { planEdit } from "../lib/plans";
import { adoptionAsked, adoptionOffered, hasUnitsFile, tabTitle } from "../lib/projectUnits";
import { offerShown, refusalOf, refusalOfOffer } from "../lib/refusals";
import type { Route } from "../lib/route";
import { unitLabel } from "../lib/undo";
import { writeEdit } from "../state/writing";
import { Banner } from "../ui/Banner";
import { UnitPanel, usePlan } from "./UnitPanel";

interface Props {
  state: State | null;
  /** The unit whose panel is open, as the address names it. */
  unit: string | undefined;
  stopped: boolean;
  onUnit: (unit: string | undefined) => void;
  onOpen: (route: Route) => void;
}

/** The open project's Units tab (spec 5.1): every unit it states or lists, the panel of the one
 * selected, and adoption for a project whose units files list no unit (spec 5.3). */
export function UnitsPage({ state, unit, stopped, onUnit, onOpen }: Props) {
  const queries = useQueryClient();
  const revision = state?.revision;
  const units = useQuery({
    queryKey: ["units", revision],
    queryFn: () => getUnits(),
    // The table stays while the next revision's units are read: swapped for a loading line on
    // every edit, it lost the reader's place and made the tab flash.
    placeholderData: (previous) => previous,
  });
  const answer = useKept(units, "units");
  // The unit whose panel closed because nothing states or lists it any longer (spec 5.4), named
  // above the table until another unit is selected or the reader leaves the tab.
  const [gone, setGone] = useState<string | null>(null);
  // Whether the adoption's preview is open, in the panel's place beside the table.
  const [previewing, setPreviewing] = useState(false);
  // A refused adopt, if any, in the tab's own words (`refusalOf`): held until a new attempt starts,
  // whatever its code, a file changed on disk included, and never let go by a revision landing
  // (`Refused`, lib/refusals.ts) - but not past the offer it was made of: once the server offers no
  // adoption the banner goes and the refusal with it, so an adoption offered again starts with
  // none (`refusalOfOffer`).
  const [refused, setRefused] = useState<string | null>(null);
  const adoptable = answer?.adoptable ?? null;
  // Asked for as soon as the banner offers it, so that Adopt applies exactly what Show changes
  // shows; a project stating no unit has nothing to adopt, and nothing is asked. Both conditions
  // are `adoptionOffered` and `adoptionAsked`, which read the server's own answer.
  const adoption = usePlan(
    answer !== undefined && adoptionAsked(answer) ? { action: "adopt" } : null,
    revision,
  );
  const adopt = useMutation({
    mutationFn: () => {
      const edit =
        adoption.data === undefined
          ? null
          : planEdit(adoption.data, unitLabel({ action: "adopt" }));
      if (edit === null) throw new Error("there is nothing to adopt");
      return writeEdit(edit);
    },
    onMutate: () => setRefused(null),
    onSuccess: () => setPreviewing(false),
    onError: (error) => setRefused(refusalOf(error)),
    // Adopting changes every row and every plan: they are asked for again, and nothing can be
    // adopted a second time while they are.
    onSettled: () =>
      Promise.all([
        queries.invalidateQueries({ queryKey: ["units"] }),
        queries.invalidateQueries({ queryKey: ["unit"] }),
        queries.invalidateQueries({ queryKey: ["unit-plan"] }),
      ]),
  });
  // Adjusted while rendering, React's own pattern for state that follows what a render is given:
  // the render in which the offer goes already draws no refusal of it.
  const offered = answer !== undefined && adoptionOffered(answer);
  const kept = refusalOfOffer(refused, offered);
  if (kept !== refused) setRefused(kept);
  // What the banner offers beside a refusal, the one rule every panel follows (`offerShown`): a
  // refused adopt said over the plan asked again, and nothing to adopt beside the plan's own
  // refusal - nor a preview of a plan so refused.
  const adopting = offerShown(refused, {
    plan: adoption.data ?? null,
    refusal: adoption.error?.message ?? null,
    pending: false,
  });

  if (answer === undefined) {
    if (units.isError) return <Banner tone="error">{units.error.message}</Banner>;
    return <p className="quiet">Reading the project's units…</p>;
  }
  const select = (next: string | undefined) => {
    setGone(null);
    setPreviewing(false);
    onUnit(next);
  };
  const preview = unit === undefined && previewing ? adopting.plan : null;
  return (
    <>
      <p className="summary">{tabTitle(answer.units, hasUnitsFile(answer))}</p>
      {/* A server that stopped answering leaves the table as it was, and says so above it. */}
      {units.isError && <Banner tone="error">{units.error.message}</Banner>}
      {gone !== null && (
        <Banner tone="warning">{gone} is no longer stated or listed in the open project.</Banner>
      )}
      {offered && (
        <AdoptBannerView
          adoptable={answer.adoptable}
          hasUnitsFile={hasUnitsFile(answer)}
          adopts={answer.adopts}
          plan={adopting.plan}
          refusal={adopting.refusal}
          onShowChanges={() => {
            select(undefined);
            setPreviewing(true);
          }}
          onAdopt={() => adopt.mutate()}
          busy={stopped || adopt.isPending}
        />
      )}
      <div className={unit !== undefined || preview !== null ? "with-panel" : undefined}>
        <div>
          <UnitsTableView units={answer} selected={unit} onSelect={select} />
        </div>
        {unit !== undefined ? (
          <UnitPanel
            key={unit}
            name={unit}
            revision={revision}
            stopped={stopped}
            onClose={() => onUnit(undefined)}
            onGone={() => {
              setGone(unit);
              onUnit(undefined);
            }}
            onMoved={select}
            onOpen={onOpen}
          />
        ) : (
          preview !== null && (
            <AdoptPanelView
              adoptable={adoptable ?? 0}
              plan={preview}
              onAdopt={() => adopt.mutate()}
              busy={stopped || adopt.isPending}
              onClose={() => setPreviewing(false)}
            />
          )
        )}
      </div>
    </>
  );
}
