import { DashboardState } from "../state/DashboardState";
// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useStore as office } from "../../vendor/paperclip-office/src/adapters/store";
import { RouterProvider } from "@tanstack/react-router";
import { makeRouter } from "../router";
import { history, currentPage, type Page } from "../navigation";
import type { Card, DashState } from "../lib/types";
import { store } from "../state";

function card(key: string, favourite = false): Card {
  return {
    key,
    updated: 1,
    runs: [],
    now: [],
    sessions: [],
    needs_you: [],
    phase: "implement",
    favourite,
  };
}

function dash(): DashState {
  return {
    cards: [card("one", true), card("two")],
    waiting: [],
    still_open: [],
    history: [],
    session_panes: {},
    repo: "/repo",
    locks: {},
    generated: 1,
  };
}

const VIEWS: Page[] = ["cto", "agents", "herdr", "history", "office"];

let root: Root;
let host: HTMLElement;

async function render(view: Page) {
  await act(async () => {
    history.replace(`/next/${view}`);
    const router = makeRouter();
    root.render(
      <DashboardState>
        <RouterProvider router={router} />
      </DashboardState>,
    );
  });
  return host;
}

describe("shared view layout", () => {
  it("dismisses the hosts dialog without leaving it hidden in the Agents menu", async () => {
    const result = await render("agents");
    const menu = result.querySelector<HTMLDetailsElement>(".agents-menu details")!;
    act(() => menu.querySelector("summary")!.click());
    act(() => menu.querySelector<HTMLButtonElement>(".hosts-btn")!.click());
    expect(document.querySelector(".hosts-modal")).not.toBeNull();
    expect(menu.open).toBe(false);
    act(() => {
      document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
    expect(document.querySelector(".hosts-modal")).toBeNull();
    act(() => menu.querySelector("summary")!.click());
    expect(document.querySelector(".hosts-modal")).toBeNull();
  });

  it("uses page URLs and follows browser navigation", async () => {
    const result = await render("agents");
    for (const view of VIEWS) {
      const link = result.querySelector<HTMLAnchorElement>(`#view-${view}`)!;
      expect(link.getAttribute("href")).toBe(`/next/${view}`);
      await act(async () => link.click());
      expect(window.location.pathname).toBe(`/next/${view}`);
      expect(currentPage()).toBe(view);
    }
    await act(async () => {
      window.history.replaceState(null, "", "/next/herdr");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(currentPage()).toBe("herdr");
    expect(result.querySelector("#view-herdr")?.getAttribute("aria-current")).toBe("page");
  });

  it.each(VIEWS)("recognizes direct %s links", async (view) => {
    await render(view);
    expect(currentPage()).toBe(view);
    await act(async () => {
      history.push(`/next/${view}/`);
    });
    expect(currentPage()).toBe(view);
  });

  it("keeps the Agents fallback on unknown paths", async () => {
    const result = await render("agents");
    await act(async () => {
      history.push("/next/unknown");
    });
    const sessions = result.querySelector('nav[aria-label="Sessions"]');
    expect(sessions).not.toBeNull();
    const cards = Array.from(sessions!.querySelectorAll("button")).find(
      (btn) => btn.getAttribute("aria-label") === "Cards",
    );
    await act(async () => cards!.click());
    expect(result.querySelector("#orc-cards")).not.toBeNull();
    expect(result.querySelector("#view-agents")?.getAttribute("aria-current")).toBe("page");
  });

  beforeEach(() => {
    host = document.body;
    vi.stubGlobal("scrollTo", vi.fn());
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    root = createRoot(host);
    localStorage.clear();
    store.set({
      state: dash(),
      herdrData: { running: false, workspaces: [], tabs: [], panes: [], focused_pane_id: null },
      favOnly: false,
      wall: false,
      offline: false,
      fleet: { filter: "all", sort: "stage", text: "", feed: true, tilesHidden: false, tpm: [] },
    });
  });

  afterEach(() => {
    delete document.documentElement.dataset.role;
    act(() => root.unmount());
    host.replaceChildren();
    vi.unstubAllGlobals();
  });

  it.each(["admin", "limited"])("applies the %s role to the CTO terminal", async (role) => {
    document.documentElement.dataset.role = role;
    const state = dash();
    state.cards = [{ ...card("cto"), cto_pane: "p3", sessions: [{ id: "coordinator", name: "cto", state: "idle" }] }];
    store.set({ state });
    const result = await render("cto");
    expect(result.querySelector('[aria-controls="cto-board"]')).toBeTruthy();
    const buttons = Array.from(result.querySelectorAll("header button"));
    expect(buttons.some((button) => button.textContent === "Terminal")).toBe(role === "admin");
  });

  it("omits terminal navigation and launch controls for limited accounts", async () => {
    document.documentElement.dataset.role = "limited";
    const result = await render("agents");
    expect(result.querySelector("#view-herdr, #view-sessions, #newsess, [data-act=end]")).toBeNull();
    expect(result.querySelector("#view-agents")).toBeTruthy();
    expect(result.querySelector("[data-thread-item]")).toBeTruthy();
    expect(
      result.querySelector(
        '[aria-label="Favourite session"], [aria-label="New workspace"], [aria-label="New thread"], #card-terminal',
      ),
    ).toBeNull();
  });

  it.each(VIEWS)("renders the collapsed navigation and status on %s", async (view) => {
    const result = await render(view);
    const tabs = result.querySelectorAll('nav[aria-label="Dashboard view"] a');
    expect(result.querySelectorAll("header details[open]")).toHaveLength(0);
    expect(result.querySelectorAll("header details")).toHaveLength(view === "agents" ? 1 : 2);
    if (view === "agents") {
      expect(document.documentElement.classList.contains("agents-page")).toBe(true);
      for (const id of ["meta", "newsess", "fsort", "ftiles", "ftext"]) {
        expect(result.querySelector(`.agents-menu details:not([open]) #${id}`)).not.toBeNull();
      }
    }
    expect(Array.from(tabs, (tab) => tab.firstChild?.textContent)).toEqual([
      "CTO",
      "Agents",
      "Herdr",
      "History",
      "Office",
      "Sessions",
    ]);
    expect(result.querySelector(`#view-${view}`)?.getAttribute("aria-current")).toBe("page");
    expect(result.querySelector("#view-agents .viewtab-count")?.textContent).toBe("2");
    expect(result.querySelector("#fwall")).not.toBeNull();
    expect(result.querySelector("#meta")).not.toBeNull();
  });

  it("opens the CTO desk directly and returns to the floor without a stale monitor", async () => {
    const result = await render("office");
    await act(async () => office.setState({ selectedId: "cto" }));
    expect(currentPage()).toBe("cto");
    expect(result.querySelector(".cto-space")).not.toBeNull();
    expect(result.querySelector('[aria-label="Agent view"]')).toBeNull();
    expect(office.getState().selectedId).toBeNull();
    await act(async () => result.querySelector<HTMLAnchorElement>("#view-office")!.click());
    expect(currentPage()).toBe("office");
  });

  it("names the focused linked host in the status", async () => {
    act(() => store.set({ node: "gpu", nodes: [{ id: "gpu", label: "GPU box", host: "10.0.0.2", port: 8766 }] }));
    const result = await render("office");
    expect(result.querySelector("#meta .node-label")?.textContent).toBe("GPU box");
    act(() => store.set({ node: "", nodes: [] }));
    expect(result.querySelector("#meta .node-label")).toBeNull();
  });

  it.each(VIEWS)("renders New session on every view and Agents actions only on agents: %s", async (view) => {
    const result = await render(view);
    const expected = view === "agents" ? 1 : 0;
    expect(result.querySelectorAll("#newsess")).toHaveLength(1);
    expect(result.querySelectorAll("#favsw")).toHaveLength(expected);
    expect(result.querySelectorAll("#ffeed")).toHaveLength(expected);
  });

  it("keeps the layout mounted while switching views with an inline card open", async () => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => ({ matches: true })),
    );
    const result = await render("agents");
    const header = result.querySelector("header");
    const main = result.querySelector("main");

    act(() => result.querySelector<HTMLButtonElement>('[data-orc="one"]')!.click());
    expect(result.querySelector("#orc-detail > #panel")).not.toBeNull();
    await act(async () => result.querySelector<HTMLButtonElement>("#view-herdr")!.click());
    expect(result.querySelector("header")).toBe(header);
    expect(result.querySelector("main")).toBe(main);
    await act(async () => result.querySelector<HTMLButtonElement>("#view-history")!.click());
    expect(result.querySelector("header")).toBe(header);
    expect(result.querySelector("main")).toBe(main);
  });
});
