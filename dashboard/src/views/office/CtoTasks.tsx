import { bucketStatus, sessionTodos, toneStatus } from "../../lib/taskStatus";
import type { Card } from "../../lib/types";
import { taskStatusIcon, taskStatusLabel } from "../../panel/TaskList";
import { cardLabel, hostKey, type OfficeHost } from "./model";

export type CtoTask = { key: string; office: string; host: string; card: Card; session: string; id: string; title: string; status: string };

const GROUPS: [string, string][] = [
  ["in_progress", "In progress"],
  ["waiting", "Waiting"],
  ["blocked", "Blocked"],
  ["verifying", "Verifying"],
  ["pending", "Pending"],
  ["scheduled", "Scheduled"],
  ["done", "Done"],
];
const SHOWN = new Set(GROUPS.map(([bucket]) => bucket));

/** Every session's merged task list on every host, each row naming its session. */
export function ctoTasks(hosts: OfficeHost[]): CtoTask[] {
  return hosts.flatMap((host) =>
    (host.state?.cards ?? []).flatMap((card) =>
      card.sessions.flatMap((session) =>
        ((sessionTodos(session)?.items ?? []) as Record<string, string>[]).map((item, index) => ({
          key: `${hostKey(host.id, card.key)}:${session.id}:${item.id || index}`,
          office: hostKey(host.id, card.key),
          host: host.id,
          card,
          session: cardLabel(card),
          id: item.id || "",
          title: item.title || item.id || "(untitled)",
          status: bucketStatus(item),
        })),
      ),
    ),
  );
}

/** The CTO's Tasks tab: all tasks grouped by status; a click opens the task's session. */
export function CtoTasks({ hosts, open }: { hosts: OfficeHost[]; open(task: CtoTask): void }) {
  const tasks = ctoTasks(hosts).filter((task) => SHOWN.has(task.status));
  if (!tasks.length) return <div className="office-tasks"><p>No tasks in any session.</p></div>;
  return (
    <div className="office-tasks cto-tasks">
      {GROUPS.map(([bucket, label]) => {
        const rows = tasks.filter((task) => task.status === bucket);
        if (!rows.length) return null;
        return (
          <section key={bucket} aria-label={label}>
            <h3 className="ot-group">
              {label} <span>{rows.length}</span>
            </h3>
            {rows.map((task) => (
              <button key={task.key} type="button" className="ct-row" onClick={() => open(task)}>
                <span
                  dangerouslySetInnerHTML={{ __html: taskStatusIcon(toneStatus({ status: task.status }), false, false) }}
                />
                <span className="ct-title">
                  {task.id && <b>{task.id}</b>} {task.title}
                </span>
                <span className="ct-session" title={`Open ${task.session}`}>
                  {task.session}
                </span>
                <span className="office-visually-hidden">{taskStatusLabel(task.status)}</span>
              </button>
            ))}
          </section>
        );
      })}
    </div>
  );
}
