import type { PlanReply } from "../api/types";
import { consequence, PLANNING, planning, shownChanges } from "../lib/plans";
import type { Offered } from "../lib/refusals";
import { Button } from "../ui/Button";
import { Changes } from "./Changes";

/** What a panel's change says of its plan when the view gives no sentence of its own: what the
 * plan changes, as the Files tab says it (`consequence`, `lib/plans.ts`). */
const PLAN_CONSEQUENCE = (plan: PlanReply) => consequence(plan.changes);

/**
 * One change's part of a vocabulary's panel: why it cannot be applied, if it cannot; then, once
 * its plan has come, what it changes, the lines it changes once Show changes opens them, and the
 * button that applies it. A change refused on Apply - a file changed on disk - says so above the
 * plan asked for again, which the reader then applies or not.
 *
 * The unit, constant, section and raster panels draw it alike. A view whose plan is worth a
 * sentence of its own - the unit panel's - passes `sentence`; the others leave it out.
 */
export function Outcome({
  offer,
  sentence = PLAN_CONSEQUENCE,
  label,
  variant,
  shown,
  onShown,
  onApply,
  busy,
}: {
  offer: Offered<PlanReply> | null;
  sentence?: (plan: PlanReply) => string;
  label: (plan: PlanReply) => string;
  variant: "primary" | "secondary";
  shown: boolean;
  onShown: (shown: boolean) => void;
  onApply: () => void;
  busy: boolean;
}) {
  if (offer === null) return null;
  const { plan, refusal } = offer;
  return (
    <>
      {refusal !== null && (
        <p className="panel-refusal" role="status">
          {refusal}
        </p>
      )}
      {plan !== null && <p className="consequence">{sentence(plan)}</p>}
      {planning(offer) && <p className="consequence">{PLANNING}</p>}
      {plan !== null && plan.changes.length > 0 && (
        <>
          {shown && <Changes changes={shownChanges(plan.changes)} />}
          <div className="panel-actions">
            <Button variant="link" onPress={() => onShown(!shown)}>
              {shown ? "Hide changes" : "Show changes"}
            </Button>
            <Button variant={variant} isDisabled={busy || offer.pending} onPress={onApply}>
              {label(plan)}
            </Button>
          </div>
        </>
      )}
    </>
  );
}
