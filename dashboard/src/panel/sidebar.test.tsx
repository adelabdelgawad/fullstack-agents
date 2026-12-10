// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { Card, DashState } from "../lib/types";
import { SessionSidebar, WithSidebar } from "./SessionSidebar";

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
  vi.unstubAllGlobals();
});

function render(c: Card) {
  const element = document.createElement("div");
  root = createRoot(element);
  act(() => root!.render(<SessionSidebar card={c} state={state} />));
  return element;
}

it("counts each row by its stored status: waiting rows are blocked and verifying rows are not in progress", () => {
  const waiting = {
    ...tracking,
    items: [
      { id: "W1", title: "Waits on W2", status: "blocked", display_status: "waiting_row", waiting_on: "W2" },
      { id: "W2", title: "Waits on tests", status: "blocked", display_status: "waiting_worker", waiting_on: "worker" },
      { id: "W3", title: "Peer edits", status: "blocked" },
      { id: "W4", title: "Tests running", status: "verifying" },
    ],
  };
  const element = render(card(waiting));
  expect(element.querySelector(".wf-summary")?.textContent).toContain("0 in progress · 1 verifying · 3 blocked");
  expect(element.querySelectorAll(".wf-todo.is-now").length).toBe(1);
});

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

it("merges built-in tasks and ledger rows into one list, a row named by a built-in task once", () => {
  const c = card(tracking);
  (c.sessions[0] as any).builtin_tasks = {
    format: "builtin", title: "Built-in tasks", completed: 1, total: 2, counts: {},
    items: [
      { id: "1", title: "T2: Approve workflow runs", status: "done" },
      { id: "2", title: "Native follow-up", status: "in_progress" },
    ],
  };
  const element = render(c);
  expect(element.querySelectorAll(".wf-summary")).toHaveLength(1);
  expect(element.querySelector(".wf-summary")?.textContent).toContain("Todos 2/4");
  expect(element.querySelector(".wf-count")?.textContent).toBe("2/4");
  expect(Array.from(element.querySelectorAll(".wf-todo-title")).map((row) => row.textContent)).toEqual([
    "T2: Approve workflow runs",
    "Native follow-up",
    "Inventory open PRs",
    "Fix clippy failures",
  ]);
});

it("shows a built-in-only session once", () => {
  const element = render(card({ ...tracking, format: "builtin" }));
  expect(element.querySelectorAll(".wf-summary")).toHaveLength(1);
});

it("offers Todos and History only, and switches to History", () => {
  const element = render(card({ ...tracking, file: undefined }));
  const tabs = Array.from(element.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
  expect(tabs.map((b) => b.textContent)).toEqual(["Todos", "History"]);
  act(() => tabs[1].click());
  expect(element.querySelector(".wf-body")?.textContent).toContain("Loading history");
});

it("says when the session has no tracked tasks", () => {
  expect(render(card()).querySelector(".wf-body")?.textContent).toContain("No tracked tasks");
});

const head = (element: HTMLElement, group: string) =>
  element.querySelector<HTMLButtonElement>(`[data-group="${group}"] > .wf-head`)!;
const openGroups = (element: HTMLElement) =>
  Array.from(element.querySelectorAll(".wf-group.is-open")).map((g) => g.getAttribute("data-group"));

it("keeps exactly one group expanded and remembers it", () => {
  const element = render(card(tracking));
  expect(openGroups(element)).toEqual(["workflow"]);
  act(() => head(element, "questions").click());
  expect(openGroups(element)).toEqual(["questions"]);
  expect(element.querySelector(".wf-tabs")).toBeNull();
  expect(head(element, "workflow").getAttribute("aria-expanded")).toBe("false");
  expect(localStorage.getItem("sidebar:open")).toBe("questions");
  act(() => head(element, "questions").click());
  expect(openGroups(element)).toEqual(["questions"]);
  act(() => root!.unmount());
  root = null;
  expect(openGroups(render(card(tracking)))).toEqual(["questions"]);
});

it("lists the session's questions newest first with their answers and state", async () => {
  const questions = [
    { question: "Why is the build red?", asked: 1, answer: "A **lint** error.", answered: 2, done: true },
    { question: "Is the deploy safe?", asked: 3, answer: "", answered: 0, done: false },
  ];
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ questions }), { status: 200 })));
  localStorage.setItem("sidebar:open", "questions");
  const element = render({ ...card(tracking), sessions: [{ id: "q1" }] } as unknown as Card);
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
  const rows = Array.from(element.querySelectorAll(".wf-question"));
  expect(rows.map((row) => row.querySelector(".wf-question-text")?.textContent)).toEqual([
    "Is the deploy safe?",
    "Why is the build red?",
  ]);
  expect(rows[0].classList.contains("is-now")).toBe(true);
  expect(rows[0].textContent).toContain("No answer yet");
  expect(rows[1].querySelector(".wf-answer")?.textContent).toContain("A lint error.");
  expect(head(element, "questions").querySelector(".wf-count")?.textContent).toBe("1 open · 2");
});

it("collapses the whole sidebar column to a labelled strip right of the view, and remembers it", () => {
  const element = document.createElement("div");
  root = createRoot(element);
  act(() =>
    root!.render(
      <WithSidebar card={card(tracking)} state={state}>
        <p>view</p>
      </WithSidebar>,
    ),
  );
  const toggle = () => element.querySelector<HTMLButtonElement>(".wf-side > .col-toggle")!;
  expect(element.querySelector(".wf-side .wf-panel")).not.toBeNull();
  expect(toggle().textContent).toBe("›");
  act(() => toggle().click());
  expect(element.querySelector(".wf-panel")).toBeNull();
  expect(element.querySelector(".wf-side.is-collapsed > .col-strip")?.textContent).toBe("Workflow & Questions");
  expect(toggle().getAttribute("aria-label")).toBe("Expand workflow & questions");
  expect(toggle().textContent).toBe("‹");
  expect(localStorage.getItem("sidebar:column:open")).toBe("0");
  expect(element.querySelector(".wf-main")?.textContent).toBe("view");
  act(() => element.querySelector<HTMLButtonElement>(".col-strip")!.click());
  expect(element.querySelector(".wf-side .wf-panel")).not.toBeNull();
});
