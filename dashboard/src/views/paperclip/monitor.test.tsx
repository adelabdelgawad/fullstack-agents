import { afterEach, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { AgentMonitor } from "./AgentMonitor";
import { AgentTabsProvider } from "./AgentTabs";
import { IssuesPanel } from "../office/IssuesPanel";
import { useStore } from "../../../vendor/paperclip-office/src/adapters/store";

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

it("renders dashboard tabs first and clears selection on Escape", () => {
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
    const tabs = element.querySelectorAll<HTMLButtonElement>('[role="tab"]');
    expect(Array.from(tabs).map((tab) => tab.querySelector(".am-dock-label")?.textContent)).toEqual([
      "Information",
      "Console",
      "Chat",
      "Status",
      "Issues",
      "Runs",
      "Tasks",
    ]);
    expect(
      Array.from(tabs)
        .slice(0, 2)
        .map((tab) => tab.textContent),
    ).toEqual(["ⓘInformation", "⌨Console"]);
    expect(render).toHaveBeenCalledWith("Information", "worker", expect.any(Function));
    act(() => tabs[1].click());
    expect(render).toHaveBeenCalledWith("Console", "worker", expect.any(Function));
    act(() => tabs[4].click());
    expect(element.textContent).toContain("User prompt");
    expect(element.querySelector(".oi-title")?.textContent).toBe("Lead understanding");
    expect(Array.from(element.querySelectorAll("h3")).map((node) => node.textContent)).toEqual(["Open 1"]);
    act(() => tabs[5].click());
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
    const tabs = Array.from(element.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
    expect(tabs.map((tab) => tab.querySelector(".am-dock-label")?.textContent)).toEqual([
      "Information",
      "Chat",
      "Herdr",
    ]);
    for (const [index, name] of [
      [1, "Chat"],
      [2, "Herdr"],
    ] as const) {
      act(() => tabs[index].click());
      expect(render).toHaveBeenLastCalledWith(name, "cto", expect.any(Function));
      expect(element.querySelector(".am-window-body.am-dashboard")?.textContent).toBe("Dashboard view");
    }
  } finally {
    act(() => root.unmount());
    element.remove();
  }
});
