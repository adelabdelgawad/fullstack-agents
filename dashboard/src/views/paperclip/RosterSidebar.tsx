// Dashboard layer over Paperclip's roster (aliased in vite/paperclip.ts): the left list names sessions and the CTO
// only. A session's workers and helpers (sub-sessions) stay on the floor but are not listed. The Office view gives
// the roster its own column (officeSlots): it renders there, always open, while the column owns collapsing, so the
// floor keeps its full width.
import { useEffect, useMemo, type ComponentProps } from "react";
import { createPortal } from "react-dom";
import { RosterSidebar as PaperclipRoster } from "../../../vendor/paperclip-office/src/ui/RosterSidebar";
import { useStore as useOfficeStore } from "../../../vendor/paperclip-office/src/adapters/store";
import { useOfficeSlots } from "./officeSlots";

export { ROSTER_WIDTH } from "../../../vendor/paperclip-office/src/ui/RosterSidebar";

type Props = ComponentProps<typeof PaperclipRoster>;

/** The vendor roster's own open flag; its collapse control is hidden in the column, so it stays open there. */
const VENDOR_OPEN_KEY = "office:rosterSidebar:open";

export function RosterSidebar({ data, ...rest }: Props) {
  const { docked, roster } = useOfficeSlots();
  const sessions = useMemo(
    () => (data ? { ...data, agents: data.agents.filter((agent) => agent.role === "lead") } : data),
    [data],
  );
  // Runs after the vendor roster's own effect, which reserves floor width for a roster drawn over the floor.
  useEffect(() => {
    if (roster) useOfficeStore.setState({ rosterOpen: false });
  }, [roster]);
  if (!docked) return <PaperclipRoster data={sessions} {...rest} />;
  if (!roster) return null;
  try {
    localStorage.setItem(VENDOR_OPEN_KEY, "1");
  } catch {
    // Blocked storage: the vendor roster then opens by default anyway.
  }
  return createPortal(<PaperclipRoster data={sessions} {...rest} />, roster);
}
