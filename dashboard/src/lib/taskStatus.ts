// One rule for how a ledger row reads in every view. The server (task_rules.apply_display_status) marks a `blocked`
// row whose open blockers are only worker blockers or row dependencies with display_status waiting_worker or
// waiting_row (and waiting_on); such a row reads as in progress, never as blocked.

type Row = { status?: string; display_status?: string };

const WAITING = new Set(["waiting_worker", "waiting_row"]);

export const isWaiting = (status: string): boolean => WAITING.has(status);

/** The status a view shows: the server's waiting status when it set one, else the row's own status. */
export const effectiveStatus = (item: Row): string =>
  item.display_status && isWaiting(item.display_status) ? item.display_status : item.status || "";

/** The status bucket a view counts and colours a row in: waiting and running rows count as in progress. */
export const bucketStatus = (item: Row): string => {
  const status = effectiveStatus(item);
  return status === "running" || isWaiting(status) ? "in_progress" : status;
};

type Detail = { activity?: string; live_activity?: string; note_stale?: boolean; note_age?: number };

/** What a row is doing now: its reported activity, else the lead's running background shell the server matched. */
export const rowActivity = (item: Detail): string => item.activity || item.live_activity || "";

/** "note from 25 min ago" when the server flagged the note as stale (the row's checks or status moved on). */
export const staleNoteText = (item: Detail): string =>
  item.note_stale ? `note from ${Math.max(1, Math.round((item.note_age || 0) / 60))} min ago; work has moved on` : "";
