// @vitest-environment jsdom
import { expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import type { Card } from "../lib/types";

const fake = vi.hoisted(() => ({ value: {} as Record<string, unknown>, loadHerdr: vi.fn(async () => {}) }));
vi.mock("../state", () => ({
  loadHerdr: fake.loadHerdr,
}));
vi.mock("../state/atoms", () => ({ atoms: { state: "state", herdrData: "herdrData" } }));
vi.mock("@effect/atom-react", () => ({ useAtomValue: (key: string) => fake.value[key] }));
vi.mock("./liveTerminal", () => ({ mountTerminal: () => {}, stopTerminal: () => {} }));

it("fetches the pane list again when the session's own pane is not in it, once", async () => {
  const { CardTerminal } = await import("./CardTerminal");
  const card = { key: "session:s1", sessions: [{ id: "s1", name: "fix" }], now: [] } as unknown as Card;
  fake.value = {
    state: { session_panes: { s1: "w9:p2" } },
    herdrData: { running: true, panes: [{ pane_id: "w6:p1", title: "other", status: "idle" }] },
  };
  const element = document.createElement("div");
  const root = createRoot(element);
  act(() => root.render(<CardTerminal card={card} />));
  expect(fake.loadHerdr).toHaveBeenCalledTimes(1);
  expect(fake.loadHerdr).toHaveBeenLastCalledWith(true);
  act(() => root.render(<CardTerminal card={card} />));
  expect(fake.loadHerdr).toHaveBeenCalledTimes(1);
  expect(element.textContent).toContain("No pane matches");

  fake.value = {
    ...fake.value,
    herdrData: { running: true, panes: [{ pane_id: "w9:p2", title: "fix", status: "working" }] },
  };
  act(() => root.render(<CardTerminal card={card} />));
  expect(fake.loadHerdr).toHaveBeenCalledTimes(1);
  expect(element.querySelector("[data-terminal-pane]")?.getAttribute("data-terminal-pane")).toBe("w9:p2");
  act(() => root.unmount());
});
