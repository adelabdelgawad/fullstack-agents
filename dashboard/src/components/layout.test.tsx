// @vitest-environment jsdom
import { act } from "react-dom/test-utils";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useStore as office } from "../../vendor/paperclip-office/src/adapters/store";
import { App } from "../App";
import type { Card, DashState } from "../lib/types";
import { store, viewFromPath, type View } from "../store";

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

const VIEWS: View[] = ["cto", "agents", "herdr", "history", "office"];

let root: Root;
let host: HTMLElement;

function render(view: View): HTMLElement {
  act(() => {
    store.set({ view });
    root.render(<App />);
  });
  return host;
}

describe("shared view layout", () => {
  it("dismisses the hosts dialog without leaving it hidden in the Agents menu", () => {
    const result = render("agents");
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

  it("uses page URLs and follows browser navigation", () => {
    const result = render("agents");
    for (const view of VIEWS) {
      const link = result.querySelector<HTMLAnchorElement>(`#view-${view}`)!;
      expect(link.getAttribute("href")).toBe(`/next/${view}`);
      act(() => link.click());
      expect(window.location.pathname).toBe(`/next/${view}`);
      expect(store.get().view).toBe(view);
    }
    act(() => {
      window.history.replaceState(null, "", "/next/herdr");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(store.get().view).toBe("herdr");
    expect(result.querySelector("#view-herdr")?.getAttribute("aria-current")).toBe("page");
  });

  it.each(VIEWS)("recognizes direct %s links", (view) => {
    expect(viewFromPath(`/next/${view}`)).toBe(view);
    expect(viewFromPath(`/next/${view}/`)).toBe(view);
  });

  beforeEach(() => {
    host = document.body;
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

  it("omits terminal navigation and launch controls for limited accounts", () => {
    document.documentElement.dataset.role = "limited";
    const result = render("agents");
    expect(result.querySelector("#view-herdr, #newsess, [data-act=end]")).toBeNull();
    expect(result.querySelector("#view-agents")).toBeTruthy();
  });

  it.each(VIEWS)("renders the collapsed navigation and status on %s", (view) => {
    const result = render(view);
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
    ]);
    expect(result.querySelector(`#view-${view}`)?.getAttribute("aria-current")).toBe("page");
    expect(result.querySelector("#view-agents .viewtab-count")?.textContent).toBe("2");
    expect(result.querySelector("#fwall")).not.toBeNull();
    expect(result.querySelector("#meta")).not.toBeNull();
  });

  it("opens the CTO desk directly and returns to the floor without a stale monitor", () => {
    const result = render("office");
    act(() => office.setState({ selectedId: "cto" }));
    expect(store.get().view).toBe("cto");
    expect(result.querySelector(".cto-space")).not.toBeNull();
    expect(result.querySelector('[aria-label="Agent view"]')).toBeNull();
    expect(office.getState().selectedId).toBeNull();
    act(() => result.querySelector<HTMLAnchorElement>("#view-office")!.click());
    expect(store.get().view).toBe("office");
  });

  it("names the focused linked host in the status", () => {
    act(() => store.set({ node: "gpu", nodes: [{ id: "gpu", label: "GPU box", host: "10.0.0.2", port: 8766 }] }));
    const result = render("office");
    expect(result.querySelector("#meta .node-label")?.textContent).toBe("GPU box");
    act(() => store.set({ node: "", nodes: [] }));
    expect(result.querySelector("#meta .node-label")).toBeNull();
  });

  it.each(VIEWS)("renders New session on every view and Agents actions only on agents: %s", (view) => {
    const result = render(view);
    const expected = view === "agents" ? 1 : 0;
    expect(result.querySelectorAll("#newsess")).toHaveLength(1);
    expect(result.querySelectorAll("#favsw")).toHaveLength(expected);
    expect(result.querySelectorAll("#ffeed")).toHaveLength(expected);
  });

  it("keeps the layout mounted while switching views with an inline card open", () => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => ({ matches: true })),
    );
    const result = render("agents");
    const header = result.querySelector("header");
    const main = result.querySelector("main");

    act(() => result.querySelector<HTMLButtonElement>('[data-orc="one"]')!.click());
    expect(result.querySelector("#orc-detail > #panel")).not.toBeNull();
    expect(() => act(() => result.querySelector<HTMLButtonElement>("#view-herdr")!.click())).not.toThrow();
    expect(result.querySelector("header")).toBe(header);
    expect(result.querySelector("main")).toBe(main);
    expect(() => act(() => result.querySelector<HTMLButtonElement>("#view-history")!.click())).not.toThrow();
    expect(result.querySelector("header")).toBe(header);
    expect(result.querySelector("main")).toBe(main);
  });
});
