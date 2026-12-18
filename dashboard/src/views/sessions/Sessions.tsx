import { useAtomValue } from "@effect/atom-react";
import { useMemo, useState } from "react";
import { ArrowLeft, Folder, PanelRight, Search, MessagesSquare } from "lucide-react";
import { atoms } from "../../state/atoms";
import { ago } from "../../lib/format";
import { filters, groups, sessionRows, type Filter, type Row } from "./sessionStatus";
import { Thread } from "./Thread";
import { Details } from "./Details";
import "../../styles/t3.css";
import "./sessions.css";

function Status({ row }: { row: Row }) {
  return (
    <span className="session-status" data-status={row.status}>
      {row.status}
    </span>
  );
}

function Browser() {
  const state = useAtomValue(atoms.state);
  const [filter, setFilter] = useState<Filter>("All");
  const [search, setSearch] = useState("");
  const [selected, select] = useState("");
  const [details, setDetails] = useState(() => window.innerWidth >= 1120);
  const rows = useMemo(() => sessionRows(state?.cards ?? []), [state]);
  const projects = groups(rows, filter, search);
  const row = rows.find((r) => r.session.id === selected);
  const waiting = rows.reduce((sum, r) => sum + r.questions.length, 0);
  return (
    <div className="sessions" data-selected={!!row} data-details={details}>
      <section className="session-picker" aria-label="Session list">
        <div className="session-controls">
          <h1>
            Sessions <span>{rows.length}</span>
          </h1>
          <label>
            <Search size={15} />
            <input
              type="search"
              placeholder="Search sessions"
              aria-label="Search sessions"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>
          <div className="session-filters">
            {filters.map((f) => (
              <button type="button" key={f} aria-pressed={f === filter} onClick={() => setFilter(f)}>
                {f}
                {f === "Waiting on you" && waiting > 0 ? " · " + waiting : ""}
              </button>
            ))}
          </div>
        </div>
        <div className="session-list">
          {!projects.size && <p>{state ? "No matching sessions." : "Loading sessions…"}</p>}
          {Array.from(projects, ([project, items]) => (
            <section key={project}>
              <h2 title={project}>
                <Folder size={15} />
                <span>{project.split(/[\\/]/).filter(Boolean).pop() || project}</span>
                <small>{items.length}</small>
              </h2>
              {items.map((item) => (
                <button
                  className="session-row"
                  type="button"
                  key={item.session.id}
                  aria-current={item === row}
                  onClick={() => select(item.session.id)}
                >
                  <strong>{item.title}</strong>
                  <span>
                    <Status row={item} />
                    <small>{ago(item.session.updated || item.card.updated)}</small>
                  </span>
                  {filter === "Waiting on you" &&
                    item.questions.map((q, i) => (
                      <span key={i} className="session-question">
                        {q.text}
                      </span>
                    ))}
                </button>
              ))}
            </section>
          ))}
        </div>
      </section>
      {row ? (
        <div className="session-content" key={row.session.id}>
          <div className="session-bar">
            <button
              className="session-back"
              type="button"
              aria-label="Back to sessions"
              onClick={() => {
                select("");
                setDetails(false);
              }}
            >
              <ArrowLeft size={18} />
            </button>
            <div>
              <strong>{row.title}</strong>
              <small>
                {[row.session.engine, row.session.branch || row.card.tree?.branch].filter(Boolean).join(" · ")}
              </small>
            </div>
            <button
              type="button"
              aria-label="Session details"
              aria-pressed={details}
              onClick={() => setDetails(!details)}
            >
              <PanelRight size={17} /> Details
            </button>
          </div>
          <Thread row={row} />
          {details && <Details row={row} />}
        </div>
      ) : (
        <div className="session-start">
          <MessagesSquare size={34} />
          <h2>Select a session</h2>
          <p>View the conversation, open tasks and latest commit.</p>
        </div>
      )}
    </div>
  );
}

export function Sessions() {
  const node = useAtomValue(atoms.node);
  return <Browser key={node} />;
}
