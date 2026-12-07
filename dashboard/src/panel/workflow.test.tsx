// @vitest-environment jsdom
import { afterEach, expect, it } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { Card, DashState } from "../lib/types";
import { WorkflowPanel } from "./WorkflowPanel";

const tracking = {
  title: "Plan",
  completed: 1,
  total: 3,
  counts: {},
  items: [
    { id: "T1", title: "Inventory open PRs", status: "done" },
    { id: "T2", title: "Approve workflow runs", status: "in_progress" },
    { id: "T3", title: "Fix clippy failures", status: "pending" },
  ],
};
const card = (task_tracking?: unknown) =>
  ({ key: "k", updated: 1, runs: [], now: [], needs_you: [], phase: "implement", sessions: [{ id: "s1", task_tracking }] }) as unknown as Card;
const state = { cards: [], waiting: [], still_open: [], history: [], session_panes: {}, repo: "/r", locks: {} } as unknown as DashState;

let root: Root | null = null;
afterEach(() => {
  act(() => root?.unmount());
  localStorage.clear();
});

function render(c: Card) {
  const element = document.createElement("div");
  root = createRoot(element);
  act(() => root!.render(<WorkflowPanel card={c} state={state} />));
  return element;
}

it("shows the todos with progress, the current one marked and done ones struck, and no percentages", () => {
  const element = render(card(tracking));
  expect(element.querySelector(".wf-count")?.textContent).toBe("1/3");
  expect(element.querySelector(".wf-summary")?.textContent).toContain("Todos 1/3");
  expect(element.querySelector(".wf-summary")?.textContent).toContain("1 in progress");
  const rows = Array.from(element.querySelectorAll(".wf-todo"));
  expect(rows.map((row) => row.querySelector(".wf-todo-title")?.textContent)).toEqual([
    "Inventory open PRs",
    "Approve workflow runs",
    "Fix clippy failures",
  ]);
  expect(rows[0].classList.contains("is-closed")).toBe(true);
  expect(rows[1].classList.contains("is-now")).toBe(true);
  expect(element.textContent).not.toContain("%");
});

it("switches to Plan and Agents, and collapses", () => {
  const element = render(card({ ...tracking, file: undefined }));
  const tab = (name: string) =>
    Array.from(element.querySelectorAll<HTMLButtonElement>('[role="tab"]')).find((b) => b.textContent === name)!;
  act(() => tab("Plan").click());
  expect(element.querySelector(".wf-body")?.textContent).toContain("No plan file");
  act(() => tab("Agents").click());
  expect(element.querySelector(".wf-body")?.textContent).toContain("No worker or audit runs");
  act(() => element.querySelector<HTMLButtonElement>(".wf-head")!.click());
  expect(element.querySelector(".wf-tabs")).toBeNull();
  expect(localStorage.getItem("workflow:open")).toBe("0");
});

it("says when the session has no tracked tasks", () => {
  expect(render(card()).querySelector(".wf-body")?.textContent).toContain("No tracked tasks");
});
