// @vitest-environment jsdom
import { expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import type { Card, DashState } from "../../lib/types";
import { CtoTasks, CtoTodos, ctoSessions, ctoTasks, ctoTodoTasks } from "./CtoTasks";

const card = (key: string, name: string, items: unknown[], extra: Record<string, unknown> = {}) =>
  ({
    key,
    sessions: [{ id: `${key}-s`, name, task_tracking: { title: `${name} scope`, items, total: items.length }, ...extra }],
  }) as unknown as Card;
const hosts = [
  { id: "", label: "Local host", state: { cards: [card("a", "Alpha", [{ id: "T1", title: "Build", status: "in_progress" }])] } as unknown as DashState },
  { id: "gpu", label: "GPU", state: { cards: [card("b", "Beta", [{ id: "T2", title: "Ship", status: "done" }])] } as unknown as DashState },
];
const requestOnly = card("c", "Gamma", [], {
  task_tracking: { format: "requests", items: [{ id: "R9", title: "Explain the router", status: "pending" }] },
});
const waiting = card("d", "Delta", [{ id: "U1", title: "Board", status: "pending" }], {
  state: "waiting",
  requests: { items: [{ id: "R4", title: "Why is it slow", status: "in_progress" }, { id: "R3", title: "Old", status: "done" }] },
});
(waiting as unknown as { now: unknown[] }).now = [{ id: "d-s", state: "waiting", need: "Approve the release?" }];
const board = [{ id: "", label: "Local host", state: { cards: [hosts[0].state.cards[0], requestOnly, waiting] } as unknown as DashState }];

const render = (value: typeof hosts, open = vi.fn()) => {
  const element = document.createElement("div");
  const root = createRoot(element);
  act(() => root.render(<CtoTasks hosts={value} open={open} />));
  return { element, root, open };
};

it("lists every session's tasks on every host with the session name", () => {
  expect(ctoTasks(hosts).map((t) => [t.office, t.session, t.id, t.status])).toEqual([
    ["a", "Alpha", "T1", "in_progress"],
    ["gpu::b", "Beta", "T2", "done"],
  ]);
});

it("puts a session's open requests, explanation-only ones too, beside its ledger rows", () => {
  const [, gamma, delta] = ctoSessions(board);
  expect(gamma.tasks.map((t) => [t.id, t.kind])).toEqual([["R9", "request"]]);
  expect(delta.tasks.map((t) => [t.id, t.kind])).toEqual([["R4", "request"], ["U1", "task"]]);
  expect([delta.scope, delta.need]).toEqual(["Delta scope", "Approve the release?"]);
});

it("prefers the session's scope card over its ledger title", () => {
  const scoped = card("e", "Echo", [{ id: "T5", title: "Wire", status: "pending" }], { scope: { scope: "UCM templates editor", draft: false } });
  const [echo] = ctoSessions([{ id: "", label: "Local host", state: { cards: [scoped] } as unknown as DashState }]);
  expect(echo.scope).toBe("UCM templates editor");
});

it("shows Needs you first, then each session with its scope; a request-only session shows its request", () => {
  const { element, root } = render(board as typeof hosts);
  const sections = Array.from(element.querySelectorAll<HTMLElement>(":scope .cto-tasks > section"), (s) => s.getAttribute("aria-label"));
  expect(sections).toEqual(["Needs you", "Alpha", "Gamma"]);
  const needs = element.querySelector(".ct-needs-you")!;
  expect(needs.textContent).toContain("Approve the release?");
  expect(needs.textContent).toContain("Delta scope");
  expect(element.querySelector('section[aria-label="Gamma"]')!.textContent).toContain("Explain the router");
  act(() => root.unmount());
});

it("the status filter keeps the old by-status view, and a click opens the task's session", () => {
  const { element, root, open } = render(hosts);
  const select = element.querySelector("select")!;
  act(() => {
    select.value = "status";
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
  const labels = Array.from(element.querySelectorAll("section"), (s) => s.getAttribute("aria-label"));
  expect(labels).toEqual(["In progress", "Done"]);
  const rows = element.querySelectorAll<HTMLButtonElement>(".ct-row");
  expect(Array.from(rows, (row) => row.querySelector(".ct-session")?.textContent)).toEqual(["Alpha", "Beta"]);
  act(() => rows[1].click());
  expect(open.mock.calls[0][0]).toMatchObject({ office: "gpu::b", id: "T2" });
  act(() => root.unmount());
});

it("lists the CTO's requests with the session each routed one went to as its badge", () => {
  const cto = card("cto", "CTO", [], {
    task_tracking: {
      format: "requests",
      items: [
        { id: "R1", title: "Fix the build", status: "in_progress", routed_to: "a-s" },
        { id: "R2", title: "Ship it", status: "in_progress", routed_to: "b-s" },
        { id: "R3", title: "Explain", status: "pending" },
        { id: "R4", title: "Gone", status: "in_progress", routed_to: "ended" },
      ],
    },
  });
  expect(ctoTodoTasks(hosts, cto).map((t) => [t.id, t.office, t.session])).toEqual([
    ["R1", "a", "Alpha"],
    ["R2", "gpu::b", "Beta"],
    ["R3", "", ""],
    ["R4", "", ""],
  ]);
});


it("puts a request whose session waits on the user under Waiting, yellow, with the question", () => {
  const cto = card("cto", "CTO", [], {
    task_tracking: {
      format: "requests",
      items: [
        { id: "R7", title: "Release", status: "in_progress", routed_to: "d-s" },
        { id: "R8", title: "Old", status: "done", routed_to: "d-s" },
      ],
    },
  });
  const local = [{ id: "", label: "Local host", state: { cards: [waiting] } as unknown as DashState }];
  expect(ctoTodoTasks(local, cto).map((t) => [t.id, t.status, t.need])).toEqual([
    ["R7", "waiting", "Approve the release?"],
    ["R8", "done", ""],
  ]);
  const element = document.createElement("div");
  act(() => createRoot(element).render(<CtoTodos hosts={local} cto={cto} open={vi.fn()} />));
  const row = element.querySelector<HTMLElement>(".ct-row.ct-waiting")!;
  expect(row.textContent).toContain("R7");
  expect(row.title).toBe("Approve the release?");
});

it("lists the CTO folder's requests across restarts, not the new session's own task list", () => {
  const cto = card("cto", "CTO", [{ id: "1", title: "Own task", status: "in_progress" }], {
    cto_requests: { format: "requests", items: [{ id: "R4", title: "Canvas", status: "in_progress", routed_to: "a-s" }] },
  });
  expect(ctoTodoTasks(hosts, cto).map((t) => [t.id, t.session])).toEqual([["R4", "Alpha"]]);
});

it("shows the CTO's own question first, yellow, while the CTO waits on the user", () => {
  const cto = card("cto", "CTO", [], {
    task_tracking: { format: "requests", items: [{ id: "R1", title: "Fix the build", status: "in_progress" }] },
  });
  const element = document.createElement("div");
  const root = createRoot(element);
  act(() => root.render(<CtoTodos hosts={hosts} cto={cto} open={vi.fn()} />));
  expect(element.querySelector(".ct-waiting")).toBeNull();
  (cto as unknown as { now: unknown[] }).now = [{ id: "cto-s", state: "waiting", need: "Pick option A or B?" }];
  act(() => root.render(<CtoTodos hosts={hosts} cto={{ ...cto }} open={vi.fn()} />));
  const first = element.querySelector(".ct-todos")!.firstElementChild as HTMLElement;
  expect(first.classList.contains("ct-waiting")).toBe(true);
  expect(first.textContent).toBe("Waiting on you Pick option A or B?");
});

it("shows a routed request In progress only while its session runs; idle or unrouted ones are On waiting", () => {
  const running = card("r", "Runner", [], {});
  (running as unknown as { now: unknown[] }).now = [{ id: "r-s", state: "working" }];
  const local = [{ id: "", label: "Local host", state: { cards: [running, hosts[0].state.cards[0]] } as unknown as DashState }];
  const cto = card("cto", "CTO", [], {
    task_tracking: {
      format: "requests",
      items: [
        { id: "R1", title: "Running", status: "in_progress", routed_to: "r-s" },
        { id: "R2", title: "Idle session", status: "in_progress", routed_to: "a-s" },
        { id: "R3", title: "Not routed", status: "pending" },
        { id: "R4", title: "Answered", status: "done" },
      ],
    },
  });
  expect(ctoTodoTasks(local, cto).map((t) => [t.id, t.status])).toEqual([
    ["R1", "in_progress"],
    ["R2", "queued"],
    ["R3", "queued"],
    ["R4", "done"],
  ]);
  const element = document.createElement("div");
  act(() => createRoot(element).render(<CtoTodos hosts={local} cto={cto} open={vi.fn()} />));
  const headings = [...element.querySelectorAll("h3")].map((h) => h.firstChild?.textContent?.trim());
  expect(headings).toEqual(["In progress", "On waiting", "Done"]);
});

it("the Tasks tab puts each open CTO request under its routed session with live status; unrouted ones stay with the CTO", () => {
  const running = card("r", "Runner", [{ id: "U1", title: "Own row", status: "in_progress" }], {});
  (running as unknown as { now: unknown[] }).now = [{ id: "r-s", state: "working" }];
  const cto = card("cto", "CTO", [{ id: "1", title: "Stale todo", status: "in_progress" }], {
    cto_requests: {
      format: "requests",
      items: [
        { id: "R1", title: "Routed", status: "in_progress", routed_to: "r-s" },
        { id: "R2", title: "Answered", status: "in_progress" },
        { id: "R3", title: "Old", status: "done", routed_to: "r-s" },
      ],
    },
  });
  const local = [{ id: "", label: "Local host", state: { cards: [cto, running] } as unknown as DashState }];
  expect(ctoSessions(local, cto).map((s) => [s.label, s.tasks.map((t) => [t.id, t.status])])).toEqual([
    ["CTO", [["R2", "queued"]]],
    ["Runner", [["R1", "in_progress"], ["U1", "in_progress"]]],
  ]);
});
