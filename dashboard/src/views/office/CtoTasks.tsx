import { useState } from "react";
import { bucketStatus, sessionTodos, toneStatus } from "../../lib/taskStatus";
import type { Card, Session } from "../../lib/types";
import { taskStatusIcon, taskStatusLabel } from "../../panel/TaskList";
import { cardLabel, hostKey, type OfficeHost } from "./model";

export type CtoTask = {
  key: string;
  office: string;
  host: string;
  card: Card;
  session: string;
  id: string;
  title: string;
  status: string;
  kind: "request" | "task";
  /** The question the row's session waits on the user for (CTO todos only). */
  need?: string;
  /** The session id a CTO request was routed to, when a host still lists that session (CTO todos only). */
  target?: string;
};

/** One session's place on the board: its scope line, what it waits on the user for, and its rows. */
export type CtoSession = { key: string; label: string; scope: string; need: string; tasks: CtoTask[] };

const GROUPS: [string, string][] = [
  ["in_progress", "In progress"],
  ["waiting", "Waiting"],
  ["blocked", "Blocked"],
  ["verifying", "Verifying"],
  ["pending", "Pending"],
  ["scheduled", "Scheduled"],
  ["queued", "On waiting"],
  ["done", "Done"],
];
/** The CTO's requests: running now, waiting on the user, queued (routed to an idle session or not routed), done. */
const TODO_GROUPS: [string, string][] = [
  ["in_progress", "In progress"],
  ["waiting", "Waiting on you"],
  ["queued", "On waiting"],
  ["done", "Done"],
];
const ORDER = GROUPS.map(([bucket]) => bucket);
const SHOWN = new Set(ORDER);
/** Live session states that mean a turn is running (quiet: running, no output for a while). */
const RUNNING = new Set(["working", "quiet"]);
const OPEN_REQUEST = new Set(["pending", "in_progress"]);

type Item = Record<string, string>;
const itemsOf = (list: unknown): Item[] => ((list as { items?: Item[] } | undefined)?.items ?? []) as Item[];

/** A session's rows: its open requests (explanation-only ones too), then its ledger and built-in tasks. */
function sessionTasks(host: OfficeHost, card: Card, session: Session): CtoTask[] {
  const office = hostKey(host.id, card.key);
  const row = (item: Item, index: number, kind: CtoTask["kind"]): CtoTask => ({
    key: `${office}:${session.id}:${kind}:${item.id || index}`,
    office,
    host: host.id,
    card,
    session: sessionLabel(card, session),
    id: item.id || "",
    title: item.title || item.id || "(untitled)",
    status: bucketStatus(item),
    kind,
  });
  const requests = itemsOf(session.requests).filter((item) => OPEN_REQUEST.has(item.status || ""));
  const todos = sessionTodos(session);
  const kind = todos?.format === "requests" ? "request" : "task";
  return [
    ...requests.map((item, index) => row(item, index, "request")),
    ...itemsOf(todos).map((item, index) => row(item, index, kind)),
  ].filter((task) => SHOWN.has(task.status));
}

const sessionLabel = (card: Card, session: Session): string =>
  card.sessions.length > 1 ? session.name || cardLabel(card) : cardLabel(card);

/** The scope line: the session's scope card, else its ledger title. */
const scopeOf = (session: Session): string => {
  if (session.scope?.scope) return session.scope.scope;
  const tracking = session.task_tracking as { format?: string; title?: string } | undefined;
  return tracking?.format === "requests" ? "" : tracking?.title || "";
};

/** What a waiting session asks the user; the card's live view (`now`) carries the question, its sessions do not. */
const liveOf = (card: Card, session: Session): Session => card.now?.find((entry) => entry.id === session.id) ?? session;
const needOf = (card: Card, session: Session): string => {
  const live = liveOf(card, session);
  return live.state === "waiting" ? live.need || live.question || "Waiting on you" : "";
};

/** Every session's merged task list on every host, each row naming its session. */
export function ctoTasks(hosts: OfficeHost[]): CtoTask[] {
  return ctoSessions(hosts).flatMap((entry) => entry.tasks);
}

/** Every session on every host with its rows, unfinished first; sessions with nothing to show are left out. With the
 * CTO card, the CTO's open requests (live status, as in its Workflow panel) go under the session each was routed to,
 * and the CTO's own group holds only the ones routed nowhere, in place of its raw request and todo lists. */
export function ctoSessions(hosts: OfficeHost[], cto?: Card): CtoSession[] {
  const ctoId = cto?.sessions[0]?.id;
  const routed = cto ? ctoTodoTasks(hosts, cto).filter((task) => task.status !== "done") : [];
  const rowsOf = (host: OfficeHost, card: Card, session: Session): CtoTask[] =>
    session.id === ctoId
      ? routed.filter((task) => !task.target)
      : [...routed.filter((task) => task.target === session.id), ...sessionTasks(host, card, session)];
  return hosts.flatMap((host) =>
    (host.state?.cards ?? []).flatMap((card) =>
      card.sessions.flatMap((session) => {
        const tasks = rowsOf(host, card, session).sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status));
        const need = needOf(card, session);
        if (!tasks.length && !need) return [];
        const key = `${hostKey(host.id, card.key)}:${session.id}`;
        return [{ key, label: sessionLabel(card, session), scope: scopeOf(session), need, tasks }];
      }),
    ),
  );
}

function TaskRow({ task, open, showSession }: { task: CtoTask; open(task: CtoTask): void; showSession: boolean }) {
  return (
    <button
      type="button"
      className={task.status === "waiting" ? "ct-row ct-waiting" : "ct-row"}
      title={task.need || undefined}
      onClick={() => open(task)}
    >
      <span dangerouslySetInnerHTML={{ __html: taskStatusIcon(toneStatus({ status: task.status }), false, false) }} />
      <span className="ct-title">
        {task.id && <b>{task.id}</b>} {task.title}
      </span>
      {showSession && task.session ? (
        <span className="ct-session ct-badge" title={`Open ${task.session}`}>
          {task.session}
        </span>
      ) : (
        <span className="ct-session">{!showSession && task.kind === "request" ? "request" : ""}</span>
      )}
      <span className="office-visually-hidden">{taskStatusLabel(task.status)}</span>
    </button>
  );
}

function SessionGroup({ entry, open }: { entry: CtoSession; open(task: CtoTask): void }) {
  const active = entry.tasks.filter((task) => task.status !== "done");
  const done = entry.tasks.filter((task) => task.status === "done");
  return (
    <section className="ct-session-group" aria-label={entry.label}>
      <h3 className="ot-group">
        {entry.label} <span>{active.length}</span>
      </h3>
      {entry.scope && <p className="ct-scope">{entry.scope}</p>}
      {entry.need && <p className="ct-need">{entry.need}</p>}
      {active.map((task) => (
        <TaskRow key={task.key} task={task} open={open} showSession={false} />
      ))}
      {done.length > 0 && (
        <details className="ct-done">
          <summary>{done.length} done</summary>
          {done.map((task) => (
            <TaskRow key={task.key} task={task} open={open} showSession={false} />
          ))}
        </details>
      )}
    </section>
  );
}

function BySession({ sessions, open }: { sessions: CtoSession[]; open(task: CtoTask): void }) {
  const waiting = sessions.filter((entry) => entry.need);
  const working = sessions.filter((entry) => !entry.need && entry.tasks.some((task) => task.status !== "done"));
  const finished = sessions.filter((entry) => !entry.need && entry.tasks.every((task) => task.status === "done"));
  return (
    <>
      {waiting.length > 0 && (
        <section className="ct-needs-you" aria-label="Needs you">
          <h3 className="ot-group">
            Needs you <span>{waiting.length}</span>
          </h3>
          {waiting.map((entry) => (
            <SessionGroup key={entry.key} entry={entry} open={open} />
          ))}
        </section>
      )}
      {working.map((entry) => (
        <SessionGroup key={entry.key} entry={entry} open={open} />
      ))}
      {finished.length > 0 && (
        <details className="ct-done">
          <summary>{finished.length} finished sessions</summary>
          {finished.map((entry) => (
            <SessionGroup key={entry.key} entry={entry} open={open} />
          ))}
        </details>
      )}
    </>
  );
}

function ByStatus({ tasks, open, groups = GROUPS }: { tasks: CtoTask[]; open(task: CtoTask): void; groups?: [string, string][] }) {
  return (
    <>
      {groups.map(([bucket, label]) => {
        const rows = tasks.filter((task) => task.status === bucket);
        if (!rows.length) return null;
        return (
          <section key={bucket} aria-label={label}>
            <h3 className="ot-group">
              {label} <span>{rows.length}</span>
            </h3>
            {rows.map((task) => (
              <TaskRow key={task.key} task={task} open={open} showSession />
            ))}
          </section>
        );
      })}
    </>
  );
}

/** Where a routed request went: the card and session (on any host) whose session id it names (`claim --to` takes
 * only a full session id). */
function routedTarget(hosts: OfficeHost[], sid: string) {
  for (const host of hosts)
    for (const card of host.state?.cards ?? []) {
      const session = card.sessions.find((item) => item.id === sid);
      if (session)
        return {
          host: host.id,
          card,
          label: sessionLabel(card, session),
          need: needOf(card, session),
          running: RUNNING.has(liveOf(card, session).state),
        };
    }
  return null;
}

/** The CTO's own requests as rows (every request its folder received, across restarts, when the server sends them;
 * else its session's list): a routed one names the live session it went to. An open one is In progress only while
 * that session is running, Waiting while it waits on the user, and queued (On waiting) otherwise, as is one routed
 * nowhere or to a session no host lists any more. */
export function ctoTodoTasks(hosts: OfficeHost[], cto: Card): CtoTask[] {
  const session = cto.sessions[0];
  if (!session) return [];
  return itemsOf(session.cto_requests ?? sessionTodos(session)).map((item, index) => {
    const target = item.routed_to ? routedTarget(hosts, item.routed_to) : null;
    const done = bucketStatus(item) === "done";
    const need = done ? "" : target?.need || "";
    const status = done ? "done" : need ? "waiting" : target?.running ? "in_progress" : "queued";
    return {
      key: `cto:${item.id || index}`,
      office: target ? hostKey(target.host, target.card.key) : "",
      host: target?.host ?? "",
      card: target?.card ?? cto,
      session: target?.label ?? "",
      id: item.id || "",
      title: item.title || item.id || "(untitled)",
      status,
      kind: "request",
      need,
      target: target ? item.routed_to : undefined,
    };
  });
}

/** The CTO window's Workflow todos: a yellow "Waiting on you" row first while the CTO itself waits on the user, then
 * its requests by status, each routed one with its session as a badge; a click on a routed row opens that session. */
export function CtoTodos({ hosts, cto, open }: { hosts: OfficeHost[]; cto: Card; open(task: CtoTask): void }) {
  const tasks = ctoTodoTasks(hosts, cto).filter((task) => SHOWN.has(task.status));
  const need = cto.sessions[0] ? needOf(cto, cto.sessions[0]) : "";
  if (!tasks.length && !need) return <p className="wf-empty">No requests yet: ask the CTO for something.</p>;
  return (
    <div className="office-tasks ct-todos">
      {need && (
        <div className="ct-row ct-waiting ct-cto-need" role="status">
          <span className="ct-title">
            <b>Waiting on you</b> {need}
          </span>
        </div>
      )}
      <ByStatus tasks={tasks} groups={TODO_GROUPS} open={(task) => (task.office ? open(task) : undefined)} />
    </div>
  );
}

/** The CTO's Tasks tab: tasks and open requests grouped by session, Needs you first; a click opens the session. */
export function CtoTasks({ hosts, cto, open }: { hosts: OfficeHost[]; cto?: Card; open(task: CtoTask): void }) {
  const [view, setView] = useState<"session" | "status">("session");
  const sessions = ctoSessions(hosts, cto);
  const tasks = sessions.flatMap((entry) => entry.tasks);
  if (!sessions.length)
    return (
      <div className="office-tasks">
        <p>No tasks in any session.</p>
      </div>
    );
  return (
    <div className="office-tasks cto-tasks">
      <label className="ct-view">
        Group by{" "}
        <select value={view} onChange={(event) => setView(event.target.value as "session" | "status")}>
          <option value="session">Session</option>
          <option value="status">Status</option>
        </select>
      </label>
      {view === "session" ? <BySession sessions={sessions} open={open} /> : <ByStatus tasks={tasks} open={open} />}
    </div>
  );
}
