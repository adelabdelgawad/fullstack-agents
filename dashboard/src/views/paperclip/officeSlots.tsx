// Where the Office's roster and agent window render. The vendor page mounts both inside its floor box; the Office
// view gives them their own places instead: the roster a full-height column left of the page, the agent window the
// pane right of it, so the dashboard's top bar and the roster stay in view while an agent's window is open.
import { createContext, useContext } from "react";

/** `docked`: the view owns the roster column; `roster` is null while that column is collapsed. */
export type OfficeSlots = { docked: boolean; roster: HTMLElement | null; pane: HTMLElement | null };

export const OfficeSlotsContext = createContext<OfficeSlots>({ docked: false, roster: null, pane: null });

export const useOfficeSlots = (): OfficeSlots => useContext(OfficeSlotsContext);
