import { CollapsibleColumn } from "../../components/CollapsibleColumn";

/** The running sessions, in a full-height column left of the office; it collapses to a labelled strip. */
export function RunningSessions({ slot }: { slot: (element: HTMLElement | null) => void }) {
  return (
    <CollapsibleColumn
      label="Running Sessions"
      side="left"
      storageKey="office:running-sessions:open"
      defaultOpen={!window.matchMedia?.("(max-width: 640px)").matches}
      className="office-roster"
    >
      <div className="office-roster-slot" ref={slot} />
    </CollapsibleColumn>
  );
}
