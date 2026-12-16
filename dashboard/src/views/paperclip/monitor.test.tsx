import { afterEach, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { AgentMonitor } from "./AgentMonitor";
import { AgentTabsProvider } from "./AgentTabs";
import { IssuesPanel } from "../office/IssuesPanel";
import { useStore } from "../../../vendor/paperclip-office/src/adapters/store";
import { OfficeSlotsContext } from "./officeSlots";

vi.mock("../../../vendor/paperclip-office/sdk", () => ({
  usePluginData: () => ({
    data: { agent: { name: "Worker" }, office: { state: "working", levelName: "Member" } },
    refresh: () => {},
  }),
  useHostNavigation: () => ({ linkProps: () => ({}) }),
}));

afterEach(() => {
  useStore.setState({ selectedId: null, fullscreenAgentId: null });
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("renders a compact view picker and clears selection on Escape", () => {
  vi.useFakeTimers();
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => setTimeout(callback, 0));
  vi.stubGlobal("cancelAnimationFrame", clearTimeout);
  const element = document.createElement("div");
  document.body.append(element);
  const root = createRoot(element);
  const render = vi.fn((tab: string, id: string) =>
    tab === "Issues" ? (
      <IssuesPanel
        issues={{
          open: [
            {
              id: "I1",
              text: "User prompt",
              understanding: "Lead understanding",
              status: "open",
              at: null,
              done_at: null,
            },
          ],
          in_progress: [],
          unowned: [],
          done: [],
        }}
      />
    ) : (
      <span>
        {tab}:{id}
      </span>
    ),
  );
  try {
    useStore.setState({ selectedId: "worker" });
    act(() =>
      root.render(
        <AgentTabsProvider
          value={{ render, tabsFor: () => ["Information", "Console", "Chat", "Status", "Issues", "Runs", "Tasks"] }}
        >
          <AgentMonitor companyId="test" />
        </AgentTabsProvider>,
      ),
    );
    expect(useStore.getState().fullscreenAgentId).toBe("worker");
    const views = element.querySelector<HTMLSelectElement>('select[aria-label="Agent view"]')!;
    expect(Array.from(views.options, (option) => option.value)).toEqual([
      "Information",
      "Console",
      "Chat",
      "Status",
      "Issues",
      "Runs",
      "Tasks",
    ]);
    expect(element.querySelector(".am-crt")).toBeNull();
    expect(render).toHaveBeenCalledWith("Information", "worker", expect.any(Function));
    act(() => {
      views.selectedIndex = 1;
      views.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(render).toHaveBeenCalledWith("Console", "worker", expect.any(Function));
    act(() => {
      views.selectedIndex = 4;
      views.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(element.textContent).toContain("User prompt");
    expect(element.querySelector(".oi-title")?.textContent).toBe("Lead understanding");
    expect(Array.from(element.querySelectorAll("h3")).map((node) => node.textContent)).toEqual(["Open 1"]);
    act(() => {
      views.selectedIndex = 5;
      views.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(render).toHaveBeenCalledWith("Runs", "worker", expect.any(Function));
    act(() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })));
    act(() => vi.advanceTimersByTime(250));
    expect(useStore.getState().selectedId).toBeNull();
  } finally {
    act(() => root.unmount());
    expect(useStore.getState().fullscreenAgentId).toBeNull();
    element.remove();
  }
});

it("shows the CTO dock and renders Chat and Herdr inside the dashboard body", () => {
  vi.useFakeTimers();
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => setTimeout(callback, 0));
  vi.stubGlobal("cancelAnimationFrame", clearTimeout);
  const element = document.createElement("div");
  document.body.append(element);
  const root = createRoot(element);
  const render = vi.fn(() => <span>Dashboard view</span>);
  try {
    useStore.setState({ selectedId: "cto" });
    act(() =>
      root.render(
        <AgentTabsProvider value={{ render, tabsFor: () => ["Information", "Chat", "Herdr"] }}>
          <AgentMonitor companyId="test" />
        </AgentTabsProvider>,
      ),
    );
    const views = element.querySelector<HTMLSelectElement>('select[aria-label="Agent view"]')!;
    expect(Array.from(views.options, (option) => option.value)).toEqual(["Information", "Chat", "Herdr"]);
    for (const [index, name] of [
      [1, "Chat"],
      [2, "Herdr"],
    ] as const) {
      act(() => {
        views.selectedIndex = index;
        views.dispatchEvent(new Event("change", { bubbles: true }));
      });
      expect(render).toHaveBeenLastCalledWith(name, "cto", expect.any(Function));
      expect(element.querySelector(".am-window-body.am-dashboard")?.textContent).toBe("Dashboard view");
    }
  } finally {
    act(() => root.unmount());
    element.remove();
  }
});

it("docks into the Office pane with a fullscreen button beside the clock", () => {
  vi.useFakeTimers();
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => setTimeout(callback, 0));
  vi.stubGlobal("cancelAnimationFrame", clearTimeout);
  const element = document.createElement("div");
  const pane = document.createElement("div");
  document.body.append(element, pane);
  const root = createRoot(element);
  try {
    useStore.setState({ selectedId: "worker" });
    act(() =>
      root.render(
        <OfficeSlotsContext.Provider value={{ docked: true, roster: null, pane }}>
          <AgentTabsProvider value={{ render: () => <span>view</span>, tabsFor: () => ["Information"] }}>
            <AgentMonitor companyId="test" />
          </AgentTabsProvider>
        </OfficeSlotsContext.Provider>,
      ),
    );
    expect(element.querySelector(".am-backdrop")).toBeNull();
    const backdrop = pane.querySelector<HTMLElement>(".am-backdrop.am-docked");
    expect(backdrop).not.toBeNull();
    const button = pane.querySelector<HTMLButtonElement>(".am-clock + .am-fullscreen");
    expect(button?.getAttribute("aria-label")).toBe("Fullscreen");
    const requestFullscreen = vi.fn(() => Promise.resolve());
    backdrop!.requestFullscreen = requestFullscreen;
    act(() => button!.click());
    expect(requestFullscreen).toHaveBeenCalledOnce();
  } finally {
    act(() => root.unmount());
    element.remove();
    pane.remove();
  }
});
