import {
  queryOptions,
  skipToken,
  type UseQueryResult,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useState } from "react";
import { postEdit } from "../api/client";
import type { PlanReply } from "../api/types";
import { planEdit } from "../lib/projectUnits";
import { heldOf, type Offered, offerShown, type Refused, refusalOf } from "../lib/refusals";
import { planShown } from "../lib/typing";

/**
 * How one vocabulary's plans are asked for: the first word of their query key, so that
 * invalidating one vocabulary's plans on an edit does not throw away another's (`SharedPage`'s own
 * add form invalidates `` [`${declared}-plan`] `` from the kind itself, which is this key exactly);
 * the call that asks the server; and whether a refusal is asked for again (`retry: false` says it
 * is not: a refusal the server gave this exact request would only be given again until a later
 * revision changes what it is checked against).
 */
export interface PlanRoute<Request> {
  key: string;
  ask: (request: Request) => Promise<PlanReply>;
  retry?: false;
}

/**
 * One plan, asked for again at every revision - an Apply spends the fingerprints it carries - and
 * not asked for at all while `request` is `null`.
 *
 * Keeps no placeholder while the next is asked for: the fields of a panel are debounced before
 * `request` ever reaches this hook (`useDebounced`, spec §6), and `planShown` (`lib/typing.ts`)
 * never trusts a placeholder's own answer, so one kept here would never be drawn - a `keep` option
 * once did exactly that (fix round 2's own finding), which is why there is none.
 *
 * The one place that turns a route into a query: `useOffers` asks each of a panel's plans through
 * it, and so do the tabs that ask a plan outside a panel (the Units tab's adoption, the Shared
 * files tab's add form), each with the key its panel's Apply invalidates.
 */
function planQuery<Request>(
  route: PlanRoute<Request>,
  request: Request | null,
  revision: number | undefined,
) {
  return queryOptions({
    queryKey: [route.key, request, revision],
    queryFn: request === null ? skipToken : () => route.ask(request),
    ...(route.retry === undefined ? {} : { retry: route.retry }),
  });
}

/** One plan of a route, asked for as `useOffers` asks its own (`planQuery`). */
export function usePlanQuery<Request>(
  route: PlanRoute<Request>,
  request: Request | null,
  revision: number | undefined,
) {
  return useQuery(planQuery(route, request, revision));
}

/** What a panel gives `useOffers`, beside the route its plans are asked through. */
export interface OffersOptions<Action extends string, Request> {
  route: PlanRoute<Request>;
  /** What each action asks for as the fields stand now, `null` for none: it is what an Apply
   * posts, and what the label of its undo reads. */
  requests: Record<Action, Request | null>;
  /** What each action asks the server for, `requests` once the panel has waited out the
   * keystrokes of a field typed into (`useDebounced`) - the debouncing stays the panel's. */
  asked: Record<Action, Request | null>;
  revision: number | undefined;
  /** The label an undo of the edit offers, read from the request the plan was asked for. */
  label: (request: Request) => string;
  /** The first word of each query the Apply leaves out of date, the plans' own among them: they
   * are asked for again, and nothing can be applied until they answer. */
  invalidate: readonly string[];
  /** What the panel does once an Apply was written. */
  onApplied: (action: Action) => void;
  /** What the panel does once an Apply is settled and the invalidations have answered, so that a
   * field saved goes from what was typed straight to the new text, never back through the old
   * one; `applied` says whether the edit was written. */
  onSettled?: (action: Action, applied: boolean) => void;
}

/**
 * The plan-and-Apply machinery of a panel of several writes: one plan per action, asked for again
 * at every revision; one mutation posting a plan's edit under the label of its request; the one
 * refusal the panel holds, of the action it was said for (`Refused`, `lib/refusals.ts`); and what
 * the panel shows of each action (`offer`).
 *
 * `offer` is the one rule every panel follows (`offerShown`): a refusal of an Apply said over the
 * plan asked again, and nothing to apply beside a plan's own refusal. `forget` lets the held
 * refusal go, as every choice of the reader in the panel does.
 */
export function useOffers<Action extends string, Request>(options: OffersOptions<Action, Request>) {
  const { route, requests, asked, revision } = options;
  const queries = useQueryClient();
  const [failed, setFailed] = useState<Refused<Action> | null>(null);
  // One plan per action `requests` names, in one call, so that the number of queries may differ
  // from one panel to the next and never within a panel.
  const names = Object.keys(requests) as Action[];
  const answers = useQueries({
    queries: names.map((action) => planQuery(route, asked[action], revision)),
  });
  const plans = Object.fromEntries(
    names.map((action, index) => [action, answers[index]]),
  ) as Record<Action, UseQueryResult<PlanReply>>;
  const apply = useMutation({
    mutationFn: (action: Action) => {
      const plan = plans[action].data;
      const request = requests[action];
      const edit =
        plan === undefined || request === null ? null : planEdit(plan, options.label(request));
      if (edit === null) throw new Error("there is nothing to change");
      return postEdit(edit);
    },
    onMutate: () => setFailed(null),
    onSuccess: (_reply, action) => options.onApplied(action),
    onError: (error, action) => setFailed({ about: action, text: refusalOf(error) }),
    onSettled: async (_reply, error, action) => {
      await Promise.all(
        options.invalidate.map((key) => queries.invalidateQueries({ queryKey: [key] })),
      );
      options.onSettled?.(action, error === null);
    },
  });
  /** Where one action stands: its plan, and why it was refused - on Apply, else when asked for.
   * `plan`/`refusal`/`pending` are `planShown`'s own (`lib/typing.ts`): `null`/`null`/pending
   * while the debounced request has not caught up with what the fields now say, or while the
   * answer is an earlier request's kept as a placeholder - never a plan, nor its own fetch
   * refusal, for text the reader has since typed past. */
  const offer = (action: Action): Offered<PlanReply> =>
    offerShown(heldOf(failed, action), planShown(asked[action], requests[action], plans[action]));
  return { offer, apply, forget: () => setFailed(null) };
}
