import { expect, it } from "vitest";
import { bucketStatus, effectiveStatus } from "./taskStatus";

it("reads rows the server marked waiting as in progress, never as blocked", () => {
  const worker = { status: "blocked", display_status: "waiting_worker" };
  const row = { status: "blocked", display_status: "waiting_row" };
  expect([effectiveStatus(worker), bucketStatus(worker)]).toEqual(["waiting_worker", "in_progress"]);
  expect([effectiveStatus(row), bucketStatus(row)]).toEqual(["waiting_row", "in_progress"]);
  expect(bucketStatus({ status: "blocked" })).toBe("blocked");
  expect(bucketStatus({ status: "running" })).toBe("in_progress");
  expect(bucketStatus({ status: "blocked", display_status: "other" })).toBe("blocked");
});
