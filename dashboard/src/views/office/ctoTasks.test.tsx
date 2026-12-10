// @vitest-environment jsdom
import { expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import type { Card, DashState } from "../../lib/types";
import { CtoTasks, ctoTasks } from "./CtoTasks";

const card = (key: string, name: string, items: unknown[]) =>
  ({ key, sessions: [{ id: `${key}-s`, name, task_tracking: { items, total: items.length } }] }) as unknown as Card;
const hosts = [
  { id: "", label: "Local host", state: { cards: [card("a", "Alpha", [{ id: "T1", title: "Build", status: "in_progress" }])] } as unknown as DashState },
  { id: "gpu", label: "GPU", state: { cards: [card("b", "Beta", [{ id: "T2", title: "Ship", status: "done" }])] } as unknown as DashState },
];

it("lists every session's tasks on every host with the session name", () => {
  expect(ctoTasks(hosts).map((t) => [t.office, t.session, t.id, t.status])).toEqual([
    ["a", "Alpha", "T1", "in_progress"],
    ["gpu::b", "Beta", "T2", "done"],
  ]);
});

it("opens a task's session on click", () => {
  const open = vi.fn();
  const element = document.createElement("div");
  const root = createRoot(element);
  act(() => root.render(<CtoTasks hosts={hosts} open={open} />));
  const rows = element.querySelectorAll<HTMLButtonElement>(".ct-row");
  expect(Array.from(rows, (row) => row.querySelector(".ct-session")?.textContent)).toEqual(["Alpha", "Beta"]);
  act(() => rows[1].click());
  expect(open.mock.calls[0][0]).toMatchObject({ office: "gpu::b", id: "T2" });
  act(() => root.unmount());
});
