import { useState } from "react";

const ROSTER_OPEN_KEY = "office:running-sessions:open";

/** The running sessions, in a full-height column left of the office; it collapses to a labelled strip. */
export function RunningSessions({ slot }: { slot: (element: HTMLElement | null) => void }) {
  const [open, setOpen] = useState(() => {
    try {
      return localStorage.getItem(ROSTER_OPEN_KEY) !== "0";
    } catch {
      return true;
    }
  });
  const toggle = () => {
    setOpen(!open);
    try {
      localStorage.setItem(ROSTER_OPEN_KEY, open ? "0" : "1");
    } catch {
      // Blocked storage only forgets the choice.
    }
  };
  return (
    <div className={`office-roster${open ? "" : " is-collapsed"}`} role="region" aria-label="Running sessions">
      {open ? (
        <div className="office-roster-slot" ref={slot} />
      ) : (
        <button type="button" className="office-roster-label" onClick={toggle}>
          Running Sessions
        </button>
      )}
      <button
        type="button"
        className="office-roster-toggle"
        aria-expanded={open}
        aria-label={open ? "Collapse running sessions" : "Expand running sessions"}
        onClick={toggle}
      >
        {open ? "‹" : "›"}
      </button>
    </div>
  );
}
