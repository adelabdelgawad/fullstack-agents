import { DashboardState } from "../state/DashboardState";
// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { store } from "../state";
import type { Card, DashState } from "../lib/types";
import { commands, parseDraft } from "./ctoCommands";
import { taskFor } from "./CtoModels";
import { CtoView } from "./CtoView";
import * as uploads from "../terminal/files";
import * as api from "../lib/api";

it("shows usage, sessions, chat and work together on wide screens", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(min-width: 1101px)",
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  vi.spyOn(api, "getJson").mockResolvedValue({ messages: [] });
  const element = document.createElement("div");
  const root = createRoot(element);
  const previous = store.get().state;
  try {
    store.set({ state: { cards: [] } as unknown as DashState });
    await act(async () =>
      root.render(
        <DashboardState>
          <CtoView />
        </DashboardState>,
      ),
    );
    expect(element.querySelector(".cto-space > .usage-panel")).toBeTruthy();
    expect(element.querySelector('.cto-sidebar > nav[aria-label="Sessions"]')).toBeTruthy();
    expect(element.querySelector("section.cto-chat")).toBeTruthy();
    expect(element.querySelector<HTMLElement>("#cto-board")?.hidden).toBe(false);
    expect(element.querySelector("#cto-board .cto-close")).toBeNull();
  } finally {
    act(() => root.unmount());
    store.set({ state: previous });
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  }
});

it("addresses only the verified CTO, keeps session links direct and prepares editable requests", async () => {
  const post = vi.spyOn(api, "postJson").mockResolvedValue({ ok: true });
  vi.spyOn(api, "getJson").mockResolvedValue({ messages: [] });
  const rootElement = document.createElement("div");
  document.body.appendChild(rootElement);
  const root = createRoot(rootElement);
  const lead: Card = {
    key: "lead",
    sessions: [{ id: "owner1", name: "Build", state: "working" }],
    updated: 1,
    phase: "implement",
    needs_you: [],
    runs: [],
    now: [],
  };
  const cto: Card = {
    ...lead,
    key: "host-cto",
    cto_pane: "p3",
    sessions: [
      {
        id: "coordinator",
        name: "cto",
        state: "idle",
        cto_requests: { items: [{ id: "R1", title: "Build a report", routed_to: "owner1", status: "in_progress" }] },
      },
    ],
  };
  const state = { cards: [lead, cto], session_panes: { owner1: "p1", coordinator: "p3" } } as unknown as DashState;
  const click = (selector: string) => act(() => rootElement.querySelector<HTMLButtonElement>(selector)!.click());
  try {
    store.set({ state, offline: false });
    await act(async () =>
      root.render(
        <DashboardState>
          <CtoView />
        </DashboardState>,
      ),
    );
    expect(rootElement.querySelector<HTMLElement>(".cto-board")!.hidden).toBe(true);
    click('[aria-controls="cto-board"]');
    expect(rootElement.querySelector<HTMLElement>(".cto-board")!.hidden).toBe(false);
    click(".cto-request button");
    expect(store.get().openKey).toBe("lead");
    click(".cto-request .cto-suggest");
    const box = rootElement.querySelector("textarea")!;
    expect(box.value).toContain("R1");
    expect(rootElement.querySelector<HTMLElement>(".cto-board")!.hidden).toBe(true);
    click('[aria-controls="cto-board"]');
    click(".cto-session .cto-suggest");
    expect(box.value).toContain("owner1");
    expect(box.value).not.toContain("R1");
    expect(post).not.toHaveBeenCalled();
    await act(async () => rootElement.querySelector<HTMLButtonElement>(".cto-send button")!.click());
    expect(post).toHaveBeenCalledWith("/api/herdr/send", {
      target: "cto",
      pane: "p3",
      kind: "prompt",
      text: expect.stringContaining("owner1"),
    });
    const file = new File(["png"], "screen.png", { type: "image/png" });
    const upload = vi.spyOn(uploads, "uploadFiles").mockResolvedValue(["/tmp/example.png"]);
    vi.stubGlobal(
      "URL",
      class extends URL {
        static createObjectURL() {
          return "blob:image";
        }
        static revokeObjectURL() {}
      },
    );
    const paste = async (text = "") => {
      const event = new Event("paste", { bubbles: true, cancelable: true });
      Object.defineProperty(event, "clipboardData", {
        value: { getData: () => text, items: [{ kind: "file", getAsFile: () => file }] },
      });
      await act(async () => {
        box.dispatchEvent(event);
      });
      return event.defaultPrevented;
    };
    expect(await paste("regular text")).toBe(false);
    expect(upload).not.toHaveBeenCalled();
    expect(await paste()).toBe(true);
    expect(upload).toHaveBeenCalledWith([file], "/api/herdr/file?");
    expect(rootElement.querySelector(".cto-toolbar .cto-tools + .cto-images img")).toBeTruthy();
    click(".cto-images button");
    expect(rootElement.querySelector(".cto-images")).toBeNull();
    await paste();
    await act(async () => rootElement.querySelector<HTMLButtonElement>(".cto-send button")!.click());
    expect(post).toHaveBeenLastCalledWith(
      "/api/herdr/send",
      expect.objectContaining({
        target: "cto",
        text: "/tmp/example.png",
      }),
    );
    expect(rootElement.querySelector(".cto-images")).toBeNull();
    act(() => store.set({ state: { ...state, cards: [{ ...cto, cto_pane: undefined }, lead] } }));
    expect(rootElement.querySelector("textarea")).toBeNull();
  } finally {
    act(() => root.unmount());
    rootElement.remove();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  }
});

it.each([
  ["Plan only. Fix this module", "architecture"],
  ["Fix login and review", "debugging"],
  ["Implement search", "implementation"],
  ["Delegate to session x. Check its scope.\nInvestigate the latency", "investigation"],
  ["Choose the architecture", "decision"],
  ["Review the results for this request.", "review"],
  ["Status of the release", null],
  ["Yes", null],
])("selects a CTO route for %s", (text, expected) => expect(taskFor(text)).toBe(expected));

it("keeps navigation commands local and expands only complete prompt names", () => {
  for (const command of commands.filter((item) => !item.prompt)) {
    expect(parseDraft("/" + command.name)).toEqual({ text: "", local: command.name, missing: false });
  }
  expect(parseDraft("/work extra").missing).toBe(true);
  expect(parseDraft("/plan").missing).toBe(true);
  expect(parseDraft("/status").missing).toBe(false);
  expect(parseDraft("/plan first\nsecond").text).toMatch(/^Plan only\..*\nfirst\nsecond$/);
  expect(parseDraft("/plan/path").text).toBe("/plan/path");
  expect(taskFor(parseDraft("/delegate fix crash").text)).toBe("debugging");
  expect(taskFor(parseDraft("/review release").text)).toBe("review");
});
