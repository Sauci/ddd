import { createContext, useContext } from "react";

/** A control the focus can be given to: an element of the page's, or one of the canvas's arrows,
 * which are drawn in SVG. */
export type FocusControl = HTMLElement | SVGElement;

/**
 * What a panel and a page's heading ask of the page's keyboard focus, which the page decides
 * (`hooks/focus.ts`) and a control only asks for, so that `ui` imports nothing of the page: the
 * root provides it around everything it draws (`PanelFocusContext`), and so does the stories'
 * own provider.
 */
export interface PanelFocus {
  /** The control a panel is opened from, as it is first drawn, or `null`. */
  openerNow: () => FocusControl | null;
  /** Notes a panel titled `title` drawn from `opener`; answers the slot it stands in. */
  panelDrawn: (
    panel: HTMLElement,
    title: string,
    opener: FocusControl | null,
  ) => HTMLElement | null;
  /** Notes a panel taken away from `slot`. */
  panelGone: (slot: HTMLElement | null) => void;
  /** Gives the focus back to where `panel` was opened from, as Close is pressed in it. */
  returnFromPanel: (panel: HTMLElement) => void;
  /** Gives `heading`, a page's heading drawn, the focus a change of page asked for, if it waits. */
  takePageHeading: (heading: HTMLElement) => void;
}

/** What provides `PanelFocus`; `null` where nothing does, which `usePanelFocus` refuses. */
export const PanelFocusContext = createContext<PanelFocus | null>(null);

/** The page's `PanelFocus`: what a panel and a page's heading ask the focus of. */
export function usePanelFocus(): PanelFocus {
  const focus = useContext(PanelFocusContext);
  if (focus === null) throw new Error("no PanelFocus is provided around this panel or heading");
  return focus;
}
