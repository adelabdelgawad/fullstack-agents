import { expect, it } from "vitest";
import { bucketStatus, effectiveStatus, rowActivity, staleNoteText } from "./taskStatus";

it("reads rows the server marked waiting as in progress, never as blocked", () => {
  const worker = { status: "blocked", display_status: "waiting_worker" };
  const row = { status: "blocked", display_status: "waiting_row" };
  expect([effectiveStatus(worker), bucketStatus(worker)]).toEqual(["waiting_worker", "in_progress"]);
  expect([effectiveStatus(row), bucketStatus(row)]).toEqual(["waiting_row", "in_progress"]);
  expect(bucketStatus({ status: "blocked" })).toBe("blocked");
  expect(bucketStatus({ status: "running" })).toBe("in_progress");
  expect(bucketStatus({ status: "blocked", display_status: "other" })).toBe("blocked");
});

it("shows a row's reported activity before the lead's running shell, and dates a stale note", () => {
  expect(rowActivity({ activity: "Tracing", live_activity: "shell · tests" })).toBe("Tracing");
  expect(rowActivity({ live_activity: "shell · tests" })).toBe("shell · tests");
  expect(staleNoteText({ note_stale: true, note_age: 1500 })).toBe("note from 25 min ago; work has moved on");
  expect(staleNoteText({ note_age: 1500 })).toBe("");
});
