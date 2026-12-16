// A side column that collapses to a narrow strip carrying its label written vertically. The toggle sits at the
// column's vertical middle on the edge facing the content; the open state is remembered per column.
import { useState, type ReactNode } from "react";
import "../styles/column.css";

function readOpen(storageKey: string, defaultOpen: boolean): boolean {
  try {
    const saved = localStorage.getItem(storageKey);
    return saved === null ? defaultOpen : saved !== "0";
  } catch {
    return defaultOpen;
  }
}

type Props = {
  /** Text of the collapsed strip and the column's accessible name. */
  label: string;
  /** Which side of the content the column is on: its toggle sits on the opposite edge. */
  side: "left" | "right";
  storageKey: string;
  className?: string;
  defaultOpen?: boolean;
  children: ReactNode;
};

export function CollapsibleColumn({ label, side, storageKey, className = "", defaultOpen = true, children }: Props) {
  const [open, setOpen] = useState(() => readOpen(storageKey, defaultOpen));
  const toggle = () => {
    setOpen(!open);
    try {
      localStorage.setItem(storageKey, open ? "0" : "1");
    } catch {
      // Blocked storage only forgets the choice.
    }
  };
  const [collapseArrow, expandArrow] = side === "left" ? ["‹", "›"] : ["›", "‹"];
  return (
    <div
      className={`col col-${side}${open ? "" : " is-collapsed"}${className ? ` ${className}` : ""}`}
      role="region"
      aria-label={label}
    >
      {open ? (
        children
      ) : (
        <button type="button" className="col-strip" onClick={toggle}>
          {label}
        </button>
      )}
      <button
        type="button"
        className="col-toggle"
        aria-expanded={open}
        aria-label={`${open ? "Collapse" : "Expand"} ${label.toLowerCase()}`}
        onClick={toggle}
      >
        {open ? collapseArrow : expandArrow}
      </button>
    </div>
  );
}
