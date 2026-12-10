import { expect, it } from "vitest";
import { bucketStatus, effectiveStatus, mergedTodos, rowActivity, staleNoteText, toneStatus } from "./taskStatus";

it("labels and colours rows the server marked waiting as waiting, and counts them by their stored status", () => {
  const worker = { status: "blocked", display_status: "waiting_worker" };
  const row = { status: "blocked", display_status: "waiting_row" };
  expect([effectiveStatus(worker), bucketStatus(worker)]).toEqual(["waiting_worker", "blocked"]);
  expect([effectiveStatus(row), bucketStatus(row)]).toEqual(["waiting_row", "blocked"]);
  expect([toneStatus(worker), toneStatus(row), toneStatus({ status: "blocked" })]).toEqual([
    "in_progress",
    "in_progress",
    "blocked",
  ]);
  expect(bucketStatus({ status: "blocked" })).toBe("blocked");
  expect(bucketStatus({ status: "running" })).toBe("in_progress");
  expect(bucketStatus({ status: "blocked", display_status: "other" })).toBe("blocked");
});

it("merges built-in tasks and ledger rows without counting a waiting row as in progress", () => {
  const ledger = { items: [{ id: "W1", status: "blocked", display_status: "waiting_row" }], counts: { blocked: 1 } };
  const builtin = { items: [{ id: "1", title: "Other", status: "in_progress" }], total: 1, completed: 0 };
  expect(mergedTodos(ledger, builtin).counts).toEqual({ in_progress: 1, blocked: 1 });
});

it("shows a row's reported activity before the lead's running shell, and dates a stale note", () => {
  expect(rowActivity({ activity: "Tracing", live_activity: "shell · tests" })).toBe("Tracing");
  expect(rowActivity({ live_activity: "shell · tests" })).toBe("shell · tests");
  expect(staleNoteText({ note_stale: true, note_age: 1500 })).toBe("note from 25 min ago; work has moved on");
  expect(staleNoteText({ note_age: 1500 })).toBe("");
});
