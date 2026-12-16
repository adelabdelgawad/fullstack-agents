// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { RunningSessions } from "./RunningSessions";

afterEach(() => localStorage.clear());

it("collapses to a vertical Running Sessions strip and expands again, remembering the choice", () => {
  const element = document.createElement("div");
  const root = createRoot(element);
  const slot = vi.fn();
  act(() => root.render(<RunningSessions slot={slot} />));
  const column = element.querySelector(".office-roster")!;
  const toggle = () => element.querySelector<HTMLButtonElement>(".col-toggle")!;
  expect(column.classList.contains("is-collapsed")).toBe(false);
  expect(slot.mock.lastCall?.[0]).toBe(element.querySelector(".office-roster-slot"));
  expect(toggle().getAttribute("aria-expanded")).toBe("true");

  act(() => toggle().click());
  expect(element.querySelector(".office-roster")!.classList.contains("is-collapsed")).toBe(true);
  expect(element.querySelector(".office-roster-slot")).toBeNull();
  expect(slot.mock.lastCall?.[0]).toBeNull();
  expect(element.querySelector(".col-strip")?.textContent).toBe("Running Sessions");
  expect(toggle().getAttribute("aria-label")).toBe("Expand running sessions");
  expect(localStorage.getItem("office:running-sessions:open")).toBe("0");

  act(() => element.querySelector<HTMLButtonElement>(".col-strip")!.click());
  expect(element.querySelector(".office-roster-slot")).not.toBeNull();
  expect(localStorage.getItem("office:running-sessions:open")).toBe("1");
  act(() => root.unmount());
});

it("starts collapsed when the choice was saved collapsed", () => {
  localStorage.setItem("office:running-sessions:open", "0");
  const element = document.createElement("div");
  const root = createRoot(element);
  act(() => root.render(<RunningSessions slot={() => {}} />));
  expect(element.querySelector(".office-roster.is-collapsed .col-strip")).not.toBeNull();
  act(() => root.unmount());
});

it("leaves the floor wide on phones and respects an explicitly opened roster", () => {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(max-width: 640px)" }));
  const element = document.createElement("div");
  const root = createRoot(element);
  try {
    act(() => root.render(<RunningSessions slot={() => {}} />));
    expect(element.querySelector(".col-strip")).not.toBeNull();
    act(() => element.querySelector<HTMLButtonElement>(".col-strip")!.click());
    act(() => root.render(<RunningSessions key="again" slot={() => {}} />));
    expect(element.querySelector(".office-roster-slot")).not.toBeNull();
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});
