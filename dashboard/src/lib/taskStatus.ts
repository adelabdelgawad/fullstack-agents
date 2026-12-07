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
