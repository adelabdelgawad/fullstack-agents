// Dashboard layer over Paperclip's roster (aliased in vite/paperclip.ts): the left list names sessions and the CTO
// only. A session's workers and helpers (sub-sessions) stay on the floor but are not listed. The Office view gives
// the roster its own column (officeSlots): it renders there, always open, while the column owns collapsing, so the
// floor keeps its full width. Rows come from our fork (PaperclipRoster): right-click menu and a favourites filter.
import { useCallback, useEffect, useMemo } from "react";
import { createPortal } from "react-dom";
import { RosterSidebar as PaperclipRoster } from "./PaperclipRoster";
import { useStore as useOfficeStore } from "../../../vendor/paperclip-office/src/adapters/store";
import type { OfficeAgent, OfficeData } from "../../../vendor/paperclip-office/src/shared/office";
import { hostKey } from "../office/model";
import { useOfficeHosts } from "../office/useOfficeHosts";
import { useOfficeSlots } from "./officeSlots";

export { ROSTER_WIDTH } from "./PaperclipRoster";

/** The vendor floor passes its bubble toggle too; the fork's header holds the favourites filter instead. */
type Props = { data: OfficeData | null; bubblesOn?: boolean; onToggleBubbles?: () => void };

/** Favourite sessions by their office key (host-prefixed card key), which a session row carries as its issue id. */
function useIsFavourite(): (agent: OfficeAgent) => boolean {
  const hosts = useOfficeHosts();
  const keys = useMemo(
    () =>
      new Set(
        hosts.flatMap((host) =>
          (host.state?.cards ?? []).filter((card) => card.favourite).map((card) => hostKey(host.id, card.key)),
        ),
      ),
    [hosts],
  );
  return useCallback((agent: OfficeAgent) => Boolean(agent.issue && keys.has(agent.issue.id)), [keys]);
}

/** The vendor roster's own open flag; its collapse control is hidden in the column, so it stays open there. */
const VENDOR_OPEN_KEY = "office:rosterSidebar:open";

export function RosterSidebar({ data }: Props) {
  const isFavourite = useIsFavourite();
  const { docked, roster } = useOfficeSlots();
  const sessions = useMemo(
    () => (data ? { ...data, agents: data.agents.filter((agent) => agent.role === "lead") } : data),
    [data],
  );
  // Runs after the vendor roster's own effect, which reserves floor width for a roster drawn over the floor.
  useEffect(() => {
    if (roster) useOfficeStore.setState({ rosterOpen: false });
  }, [roster]);
  if (!docked) return <PaperclipRoster data={sessions} isFavourite={isFavourite} />;
  if (!roster) return null;
  try {
    localStorage.setItem(VENDOR_OPEN_KEY, "1");
  } catch {
    // Blocked storage: the vendor roster then opens by default anyway.
  }
  return createPortal(<PaperclipRoster data={sessions} isFavourite={isFavourite} />, roster);
}
