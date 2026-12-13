import { useEffect, useRef, useState } from "react";
import { atOnce, planDelay, sameRequest } from "../lib/typing";

/**
 * The value last asked for, so that typing never waits: starts at `value` itself, so a panel
 * mounted on one has nothing to wait for. A later `value` moves in at once when
 * `atOnce(value, typed)` says so - `null` (nothing to ask any more), or `typed` false (a discrete
 * commit: a chooser pick, Enter, a button) - and otherwise after `planDelay(asked)`: at once the
 * first time this ever waits, `PLAN_DELAY_MS` after every later one. A newer `value` arriving
 * before a wait is over cancels it and starts a fresh one from itself; the component unmounting
 * cancels it the same way, through the effect's own cleanup. `typed` defaults to `true`, for every
 * screen whose one debounced field is always typed into (a plain field, or a chooser wired the same
 * way). A screen whose one debounced value can also arrive from a discrete pick passes its own,
 * kept `typed` state instead - never inferred from the value itself, which a pick and typing can
 * both leave in the very same shape (`TypePanel`'s `typedLimits` and `VariablePanel`'s own of the
 * same name, each false for a pick of a `limits` row, including the row's own starting range the
 * moment it opens, true only once Min or Max is actually typed into; `DeclarePanel`'s `typedEdit`,
 * over its one combined request, the same way). This hook only ever compares the value `atOnce` and
 * `sameRequest` are given, so a screen that let `typed` follow the value's own presence, rather
 * than keeping its own record of which kind of edit it just made, would tell it a `limits` pick was
 * typing and make it wait `PLAN_DELAY_MS` for a preview that should show at once.
 *
 * Glue only, by the page's rule: no `.tsx` file of the page is to hold a decision of its domain, or
 * anything else a test ought to reach, and no hook of `src/hooks` either; each such choice belongs
 * in `src/lib`, `src/state` or `src/api`, where the unit tests' coverage gate holds it. `atOnce`,
 * `planDelay` and `sameRequest` are `src/lib`'s own. This hook decides nothing - it only runs the
 * timer `planDelay` tells it to, or skips it when `atOnce` says to move at once, and `asked`
 * (whether a wait has ever actually been timed out already) is kept only to ask `planDelay` for the
 * right one next.
 *
 * Both comparisons - the render-phase check before an immediate move and the effect's check that
 * nothing is left to wait for - are by content, with `sameRequest`, never by *reference*, since
 * every screen builds its request as a fresh object every render:
 *
 * - **It comes to rest.** A guard of `value === debounced` would be `false` on almost every render
 *   once a wait had resolved once: `setDebounced` itself causes a render, the screen rebuilds the
 *   very same request as a new object, the guard sees two different references and schedules
 *   another wait, which resolves and renders again, without end. `sameRequest` is true of two
 *   objects with the same content, whoever built them, so the guard recognises "nothing changed"
 *   and stops.
 * - **A closing gate is not kept waiting, and the move in is made once.** `ValuesPage`'s cell plan
 *   is gated by `appliesOver`: closing it makes the live request `null` at once, and `atOnce`'s
 *   null case is resolved below *during render*, not through the effect - React's own sanctioned
 *   way to derive state from a value that changed (see "Storing information from previous
 *   renders" in the React docs). An effect runs only after this render's other hooks have, too
 *   late to stop a sibling `useQuery`, reading this same `debounced` in its own key on this same
 *   render, from asking for what it no longer should; a plain wait before the *debounced* value
 *   followed would let the query be asked again for up to `PLAN_DELAY_MS` after the gate closed,
 *   including the instant a new revision lands and the query key's own `revision` changes under
 *   it. A set during render makes React render this component again straight away, and that
 *   render builds the request as a new object once more: guarded by reference, the set would find
 *   a difference every time and repeat without end, until React stops it with an error; guarded by
 *   content, the second render finds `debounced` already equal to `value` and sets nothing. The
 *   gate itself is applied after this hook (`gated`, `lib/typing.ts`): applied before it, its
 *   opening again would be a change this hook waited out, `PLAN_DELAY_MS` with nothing typed.
 */
export function useDebounced<T>(value: T, typed = true): T {
  const [debounced, setDebounced] = useState(value);
  const asked = useRef(false);
  const immediate = atOnce(value, typed);

  if (immediate && !sameRequest(debounced, value)) {
    setDebounced(value);
  }

  useEffect(() => {
    // Already at rest - true once `debounced` already matches `value`, content for content, not
    // only on the render this hook first runs - so there is nothing to wait for and no timer to
    // start. An `immediate` value is handled above, during render, and never reaches a timer.
    if (immediate || sameRequest(value, debounced)) return undefined;
    const timer = setTimeout(() => {
      setDebounced(value);
      asked.current = true;
    }, planDelay(asked.current));
    return () => clearTimeout(timer);
  }, [value, debounced, immediate]);

  return immediate ? value : debounced;
}
