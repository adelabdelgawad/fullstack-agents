// One rule for how a ledger row reads in every view. The server (task_rules.apply_display_status) marks a `blocked`
// row whose open blockers are only worker blockers or row dependencies with display_status waiting_worker or
// waiting_row (and waiting_on); such a row reads as waiting: never as blocked, and never as in progress, because
// nothing is working on it.

type Row = { status?: string; display_status?: string };

const WAITING = new Set(["waiting_worker", "waiting_row"]);

export const isWaiting = (status: string): boolean => WAITING.has(status);

/** The status a view shows: the server's waiting status when it set one, else the row's own status. */
export const effectiveStatus = (item: Row): string =>
  item.display_status && isWaiting(item.display_status) ? item.display_status : item.status || "";

/** The status bucket a view counts and groups a row in: a waiting row is "waiting", a running row in progress. */
export const bucketStatus = (item: Row): string => {
  const status = effectiveStatus(item);
  return isWaiting(status) ? "waiting" : status === "running" ? "in_progress" : status;
};

/** The colour a view gives a row: a waiting row keeps the in-progress colour, so it never looks blocked. */
export const toneStatus = (item: Row): string => {
  const bucket = bucketStatus(item);
  return bucket === "waiting" ? "in_progress" : bucket;
};

const ROW_PREFIX = /^([A-Za-z][A-Za-z0-9-]*):\s/;
const counted = (item: any) => !item.parent && item.status !== "skipped" && item.status !== "canceled";

/** One list: the built-in tasks, then the ledger rows no built-in task names as `<ROW-ID>: …`. */
export function mergedTodos(t: any, builtin: any): any {
  if (!builtin?.items?.length) return t;
  if (!t || !Object.keys(t).length || t.error) return builtin;
  const named = new Set(builtin.items.map((item: any) => ROW_PREFIX.exec(item.title || "")?.[1]).filter(Boolean));
  const rows = (t.items || []).filter((item: any) => !named.has(item.id));
  const items = [...builtin.items, ...rows];
  const counts: Record<string, number> = {};
  for (const item of items) counts[bucketStatus(item)] = (counts[bucketStatus(item)] || 0) + 1;
  return {
    ...t,
    items,
    counts,
    total: builtin.total + rows.filter(counted).length,
    completed: builtin.completed + rows.filter((item: any) => counted(item) && item.status === "done").length,
  };
}

/** The task list every view shows for a session: its tracked list merged with its built-in tasks. */
export const sessionTodos = (s: { task_tracking?: unknown; builtin_tasks?: unknown }): any =>
  mergedTodos(s.task_tracking, s.builtin_tasks);

type Detail = { activity?: string; live_activity?: string; note_stale?: boolean; note_age?: number };

/** What a row is doing now: its reported activity, else the lead's running background shell the server matched. */
export const rowActivity = (item: Detail): string => item.activity || item.live_activity || "";

/** "note from 25 min ago" when the server flagged the note as stale (the row's checks or status moved on). */
export const staleNoteText = (item: Detail): string =>
  item.note_stale ? `note from ${Math.max(1, Math.round((item.note_age || 0) / 60))} min ago; work has moved on` : "";
