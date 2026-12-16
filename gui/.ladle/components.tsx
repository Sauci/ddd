import type { GlobalProvider } from "@ladle/react";
import { panelFocus } from "../src/hooks/focus";
import { PanelFocusContext } from "../src/ui/panelFocus";
import "../src/styles/tokens.css";
import "../src/styles/app.css";
import "../src/styles/ui.css";

export const Provider: GlobalProvider = ({ children }) => (
  <PanelFocusContext value={panelFocus}>
    <div className="app story">{children}</div>
  </PanelFocusContext>
);
