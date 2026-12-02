import { useState } from "react";
import { findAgents, MAGNIFY } from "./camera";
import type { OfficeEmployee } from "./model";

/** Find an agent by name and fly to it, and magnify the floor (drag it to pan). */
export function OfficeCamera({
  employees,
  magnify,
  setMagnify,
  find,
}: {
  employees: OfficeEmployee[];
  magnify: number;
  setMagnify: (value: number) => void;
  find: (id: string | null) => void;
}) {
  const [query, setQuery] = useState("");
  const matches = findAgents(employees, query);
  const pick = (employee: OfficeEmployee) => {
    setQuery(employee.person || employee.name);
    find(employee.id);
  };
  return (
    <div className="office-camera">
      <label className="office-find">
        <span>Find an agent</span>
        <input
          type="search"
          value={query}
          placeholder="Name"
          onChange={(event) => {
            setQuery(event.target.value);
            if (!event.target.value) find(null);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && matches[0]) pick(matches[0]);
            if (event.key === "Escape") {
              setQuery("");
              find(null);
            }
          }}
        />
      </label>
      {matches.length > 0 && !matches.some((employee) => (employee.person || employee.name) === query) && (
        <ul className="office-find-results" aria-label="Matching agents">
          {matches.map((employee) => (
            <li key={employee.id}>
              <button type="button" onClick={() => pick(employee)}>
                {employee.person ? `${employee.person} (${employee.name})` : employee.name}
                <span>{employee.role === "lead" ? "leader" : employee.role}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="office-magnify" role="group" aria-label="Magnify the floor">
        {MAGNIFY.map((level) => (
          <button key={level} type="button" aria-pressed={magnify === level} onClick={() => setMagnify(level)}>
            {level * 100}%
          </button>
        ))}
      </div>
    </div>
  );
}
