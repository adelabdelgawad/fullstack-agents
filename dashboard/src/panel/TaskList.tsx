import { retroCardHtml } from "../components/retroMarkup";
import { esc } from "../lib/format";
import {
  bucketStatus,
  effectiveStatus,
  isWaiting,
  rowActivity,
  sessionTodos,
  staleNoteText,
  toneStatus,
} from "../lib/taskStatus";
import type { Card } from "../lib/types";
import { infoSection } from "./panelLib";

export const taskStatusLabel = (status: string): string =>
  (
    ({
      pending: "Pending",
      in_progress: "In progress",
      running: "In progress",
      verifying: "Verifying",
      blocked: "Blocked",
      scheduled: "Scheduled",
      done: "Done",
      skipped: "Skipped",
      canceled: "Canceled",
      waiting: "Waiting",
      queued: "On waiting",
      waiting_worker: "Waiting on worker",
      waiting_row: "Waiting on another task",
    }) as Record<string, string>
  )[status] || "Unknown";
export const taskIsActive = (item: any): boolean =>
  item.is_active === true && Date.parse(item.active_until) > Date.now();

export { effectiveStatus };

/** A waiting row names what it waits on (server's waiting_on, e.g. "H1a, worker"); other rows show their status. */
const waitLabel = (item: any, status: string): string =>
  isWaiting(status) && item.waiting_on ? `Waiting on ${item.waiting_on}` : taskStatusLabel(status);

// standalone=false is for icons nested in a container that already carries the hover text (timeline items, tiles).
export function taskStatusIcon(status: string, active = false, standalone = true): string {
  const paths: Record<string, string> = {
    pending: '<circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 2"/>',
    in_progress: '<path d="M20 12a8 8 0 1 1-3-6.2M20 4v5h-5"/>',
    verifying: '<path d="M4 12.5 9 17l11-11"/><path d="M4 6h7"/>',
    blocked: '<path d="m8 3-5 5v8l5 5h8l5-5V8l-5-5ZM12 8v5m0 3h.01"/>',
    scheduled: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8 3v4m8-4v4M12 13v3l2 1"/>',
    done: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    skipped: '<path d="m5 5 9 7-9 7ZM18 5v14"/>',
    canceled: '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6m0-6-6 6"/>',
  };
  const canonical = status === "running" || status === "waiting" || isWaiting(status) ? "in_progress" : status;
  const label = taskStatusLabel(status) + (active ? " — actively executing (agent-reported)" : "");
  const a11y = standalone ? `role="img" aria-label="${esc(label)}" title="${esc(label)}"` : `aria-hidden="true"`;
  return (
    `<span class="task-status-icon ${esc(canonical)}${active ? " executing" : ""}" ${a11y}>` +
    `<svg viewBox="0 0 24 24" width="18" height="18" ` +
    `fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" ` +
    `aria-hidden="true" focusable="false">${paths[canonical] || paths.pending}</svg></span>`
  );
}

const SESSION_STATE_LABELS: Record<string, string> = {
  executable: "Executable",
  waiting_worker: "Waiting on worker",
  waiting_user: "Waiting on you",
  waiting_external: "Waiting on capacity or external",
  done: "Done",
};
function sessionStateHtml(state: any): string {
  if (!state) return "";
  const rows = (r: string[]) => r.join(", ");
  const lines = [
    ...state.questions.map((q: any) => `${q.id}: ${q.text} — blocks ${rows(q.rows)}: ${q.why}`),
    ...state.workers.map((w: any) =>
      w.id ? `${w.id}: ${w.text} — blocks ${rows(w.rows)}` : `${w.row}: running (${w.owner})`,
    ),
    ...state.external.map((e: any) =>
      e.class === "capacity"
        ? `waiting for ${e.engine} capacity${e.until ? ` until ${e.until}` : ""}${e.offer ? ` — ${e.offer}` : ""}`
        : `${e.id}: ${e.text} — blocks ${rows(e.rows)}`,
    ),
  ];
  return (
    `<div class="task-state"><span class="pill">${esc(SESSION_STATE_LABELS[state.state] || state.state)}</span></div>` +
    `${lines.length ? `<ul class="task-blockers">${lines.map((line) => `<li>${esc(line)}</li>`).join("")}</ul>` : ""}`
  );
}

export function taskProgressHtml(c: Card, compact = false): string {
  const sessions = trackedSessions(c);
  return sessions
    .map((s) => {
      const t: any = sessionTodos(s);
      if (t.error)
        return `<div class="task-overview task-error" role="alert">Task list needs attention: ${esc(t.error)}</div>`;
      const active = t.items.filter(taskIsActive),
        percent = t.total ? Math.round((t.completed / t.total) * 100) : 0;
      const counts =
        `${active.length} actively executing · ${t.counts.in_progress ?? t.counts.running ?? 0} in progress` +
        `${t.counts.waiting ? ` · ${t.counts.waiting} waiting` : ""}` +
        `${t.format === "v2" ? ` · ${t.counts.verifying || 0} verifying` : ""} · ${t.counts.pending || 0} pending` +
        ` · ${t.counts.blocked || 0} blocked`;
      const timeline = compact
        ? ""
        : `<ol class="task-stage-timeline" aria-label="Task stage timeline">${t.items
            .map((item: any) => {
              const effective = effectiveStatus(item),
                cls = isWaiting(effective) ? "in_progress" : item.status,
                hover = `${item.id}: ${item.title}\n${taskStatusLabel(effective)}`;
              return (
                `<li class="${esc(cls)}" title="${esc(hover)}" aria-label="${esc(hover)}">` +
                `${taskStatusIcon(effective, taskIsActive(item), false)}` +
                `<small>${esc(item.id)}</small></li>`
              );
            })
            .join("")}</ol>`;
      const unrecorded = t.format === "v2" ? t.deliverables?.completion?.unrecorded || 0 : 0;
      const title =
        t.format === "v2"
          ? `${t.completed}/${t.total} deliverables done` +
            `${t.steps?.total ? ` · steps ${t.steps.completed}/${t.steps.total}` : ""}` +
            `${unrecorded ? ` · ${unrecorded} without evidence` : ""}`
          : `${t.completed}/${t.total} tasks done`;
      return retroCardHtml(
        `<section class="task-overview ${compact ? "compact" : "session-task-overview"}" aria-label="Task progress">` +
          `<div class="task-progress-title"><b>${esc(title)}</b><span>${percent}%</span></div>` +
          `<progress max="${esc(Math.max(t.total, 1))}" value="${esc(t.completed)}" aria-label="Completed tasks"></progress>` +
          `<div class="s">${esc(counts)}</div>` +
          `${compact && active.length ? `<div class="s task-current">${esc(`${active[0].id}: ${active[0].title}`)}` : ""}` +
          `${compact && active.length > 1 ? ` · +${active.length - 1} active` : ""}` +
          `${compact && active.length ? "</div>" : ""}` +
          `${timeline}${t.format === "v2" ? sessionStateHtml(t.session_state) : ""}</section>`,
        "task-progress-frame",
      );
    })
    .join("");
}

function taskRow(t: any, x: any): string {
  const effective = effectiveStatus(x),
    state = toneStatus(x),
    live = taskIsActive(x);
  const completion =
    t.format === "v2" && x.status === "done" && x.completion === "unrecorded"
      ? '<span class="tt-badge unrecorded" title="Marked done before evidence tracking, or upgraded from a legacy ledger">' +
        "no recorded evidence</span>"
      : t.format === "v2" && x.status === "done" && x.completion === "evidence_with_baseline"
        ? '<span class="tt-badge baseline" title="Completed using an attributed baseline failure">baseline failures</span>'
        : "";
  return (
    `<li class="tracked-task ${esc(state)}${live ? " executing" : ""}">${taskStatusIcon(effective, live)}` +
    `<div class="tt-main"><div class="tt-top"><b>${esc(x.id)}</b><span class="tt-title">${esc(x.title)}` +
    `${t.format === "v2" && x.parent ? ` <span class="s">(step of ${esc(x.parent)})</span>` : ""}</span>` +
    `<span class="tt-badges">` +
    `${live ? '<span class="tt-badge live" title="Agent-reported activity expires automatically; ' : ""}` +
    `${live ? 'it is separate from process detection">Actively executing</span>' : ""}` +
    `<span class="tt-badge ${esc(state)}">${esc(waitLabel(x, effective))}</span>${completion}</span></div>\n        ` +
    `<div class="s task-activity"><span class="tt-owner">${esc(x.owner || "Unassigned")}</span>` +
    `${rowActivity(x) ? ` · ${esc(rowActivity(x))}` : ""}</div>` +
    `${x.note ? `<div class="s tt-note${x.note_stale ? " is-stale" : ""}">${esc(x.note)}` : ""}` +
    `${x.note && x.note_stale ? ` <span class="tt-badge stale">${esc(staleNoteText(x))}</span>` : ""}` +
    `${x.note ? "</div>" : ""}` +
    `</div></li>`
  );
}

function tileBucket(item: any): string {
  return bucketStatus(item);
}

function tileHoverText(key: string, items: any[]): string {
  const matched = items.filter((item) => tileBucket(item) === key);
  const lines = [
    `${taskStatusLabel(key)} (${matched.length})`,
    ...matched.slice(0, 12).map((item) => `${item.id}: ${item.title}`),
  ];
  if (matched.length > 12) lines.push(`and ${matched.length - 12} more`);
  return lines.join("\n");
}

function trackedSessions(c: Card) {
  return c.sessions.filter((s) => {
    const t = sessionTodos(s);
    return t && Object.keys(t).length;
  });
}

const STATUS_ORDER: Record<string, number> = {
  in_progress: 0,
  running: 0,
  verifying: 1,
  blocked: 2,
  pending: 3,
  scheduled: 4,
  done: 5,
  skipped: 6,
  canceled: 7,
};

const sortedItems = (t: any): any[] =>
  [...t.items].sort(
    (a, b) => Number(taskIsActive(b)) - Number(taskIsActive(a)) || STATUS_ORDER[a.status] - STATUS_ORDER[b.status],
  );

function planSource(s: any, t: any): string {
  return t.file
    ? `<a class="tp-file" href="${esc(`/api/doc?sid=${encodeURIComponent(s.id)}&path=${encodeURIComponent(t.file)}`)}" target="_blank" rel="noopener">${esc(t.relative_file)}</a>`
    : `<span class="tp-file">Built-in tasks</span>`;
}

const percentDone = (t: any): number => (t.total ? Math.round((t.completed / t.total) * 100) : 0);

export function taskListHtml(c: Card): string {
  const sessions = trackedSessions(c);
  if (!sessions.length) return "";
  const body = sessions
    .map((s) => {
      const t: any = sessionTodos(s);
      if (t.error) return `<div role="alert" class="snip"><b>${esc(s.name || s.id)}</b>: ${esc(t.error)}</div>`;
      const count = (key: string) => t.counts[key] ?? (key === "in_progress" ? t.counts.running : 0) ?? 0;
      const tiles = ["in_progress", "waiting", "verifying", "blocked", "pending", "scheduled", "done", "skipped", "canceled"]
        .filter((key) => count(key) || ["in_progress", "blocked", "pending", "done"].includes(key))
        .map((key) => {
          const hover = tileHoverText(key, t.items);
          return (
            `<div class="tt-tile ${esc(key)}" title="${esc(hover)}" aria-label="${esc(hover)}">${taskStatusIcon(key, false, false)}` +
            `<div><div class="so-l">${esc(taskStatusLabel(key))}</div>` +
            `<div class="tt-n">${esc(count(key))}</div></div></div>`
          );
        })
        .join("");
      return retroCardHtml(
        `<article class="tracked-plan"><div class="tp-head"><div class="tp-title"><b>${esc(t.title || "Tasks")}</b>` +
          `${planSource(s, t)}</div>` +
          `<div class="tp-done"><b>${esc(t.completed)}/${esc(t.total)} done</b><span>${percentDone(t)}%</span></div></div>` +
          `${t.format === "v2" ? sessionStateHtml(t.session_state) : ""}\n      ` +
          `<progress max="${esc(Math.max(t.total, 1))}" value="${esc(t.completed)}" aria-label="Completed tasks"></progress>` +
          `<div class="task-counts">${tiles}</div><ul class="tracked-tasks" tabindex="0" aria-label="Tasks; scroll for more">` +
          `${sortedItems(t).map((item) => taskRow(t, item)).join("")}</ul></article>`,
        "tracked-plan-frame",
      );
    })
    .join("");
  const ok: any[] = sessions.map(sessionTodos).filter((t: any) => !t.error),
    done = ok.reduce((n, t) => n + (t.completed || 0), 0),
    all = ok.reduce((n, t) => n + (t.total || 0), 0);
  return infoSection(c, "task-list", "Tasks", body, all ? `<span class="chip">${done}/${all} done</span>` : "");
}

// The agent window's Tasks tab: always open, grouped by what needs attention, no tiles and no inner scroll box.
const TAB_GROUPS: [string, string[]][] = [
  ["Now", ["in_progress", "running", "verifying"]],
  ["Waiting", ["waiting"]],
  ["Blocked", ["blocked"]],
  ["Up next", ["pending"]],
  ["Scheduled", ["scheduled"]],
  ["Done", ["done", "skipped", "canceled"]],
];

export function taskTabHtml(c: Card): string {
  const sessions = trackedSessions(c);
  if (!sessions.length) return `<p class="am-dim office-tasks-empty">No tracked tasks for this session.</p>`;
  return sessions
    .map((s) => {
      const t: any = sessionTodos(s);
      if (t.error) return `<div role="alert" class="snip"><b>${esc(s.name || s.id)}</b>: ${esc(t.error)}</div>`;
      const items = sortedItems(t);
      const groups = TAB_GROUPS.map(([label, statuses]) => {
        const rows = items.filter((item) =>
          statuses.includes(bucketStatus(item)),
        );
        return rows.length
          ? `<h4 class="ot-group">${esc(label)} <span>${rows.length}</span></h4>` +
              `<ul class="tracked-tasks" aria-label="${esc(label)}">${rows.map((item) => taskRow(t, item)).join("")}</ul>`
          : "";
      }).join("");
      return (
        `<section class="ot-plan" aria-label="${esc(t.title || "Tasks")}"><header class="ot-head">` +
        `<b>${esc(t.title || "Tasks")}</b>${planSource(s, t)}` +
        `<span class="ot-done">${esc(t.completed)}/${esc(t.total)} done · ${percentDone(t)}%</span></header>` +
        `<progress max="${esc(Math.max(t.total, 1))}" value="${esc(t.completed)}" aria-label="Completed tasks"></progress>` +
        `${t.format === "v2" ? sessionStateHtml(t.session_state) : ""}${groups}</section>`
      );
    })
    .join("");
}
