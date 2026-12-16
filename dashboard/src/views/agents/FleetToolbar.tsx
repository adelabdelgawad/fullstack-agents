import { RetroInput } from "../../components/RetroControls";
import { setFleet, useStore } from "../../store";
import { SummaryToggle } from "./FleetTiles";

const FILTERS = [
  ["all", "All"],
  ["running", "Running"],
  ["waiting", "Waiting"],
  ["stale", "Stale"],
  ["blowouts", "Blowouts"],
];
const SORTS = [
  ["priority", "Needs you first"],
  ["stage", "Stage order"],
  ["updated", "Last update"],
  ["cost", "Cost"],
  ["context", "Context fill"],
];

export function FleetToolbar({ shown, total }: { shown: number; total: number }) {
  const fleet = useStore((state) => state.fleet);
  return (
    <div className="fleet-toolbar">
      <select
        aria-label="Filter by status"
        value={fleet.filter}
        onChange={(event) => setFleet({ filter: event.target.value })}
      >
        {FILTERS.map(([key, label]) => (
          <option key={key} value={key}>
            {key === "all" ? "All statuses" : label}
          </option>
        ))}
      </select>
      <label>
        Sort{" "}
        <select id="fsort" value={fleet.sort} onChange={(event) => setFleet({ sort: event.target.value })}>
          {SORTS.map(([key, label]) => (
            <option value={key} key={key}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <RetroInput
        id="ftext"
        type="search"
        placeholder="Filter by name, branch or model"
        value={fleet.text}
        aria-label="Filter cards"
        onChange={(event) => setFleet({ text: event.target.value })}
      />
      <span className="fcount">{shown === total ? `${total} sessions` : `${shown} of ${total} shown`}</span>
      <SummaryToggle />
    </div>
  );
}
