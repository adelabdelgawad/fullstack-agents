import { afterEach, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { AgentMonitor } from "./AgentMonitor";
import { AgentTabsProvider } from "./AgentTabs";
import { useStore } from "../../../vendor/paperclip-office/src/adapters/store";

vi.mock("../../../vendor/paperclip-office/sdk", () => ({
  usePluginData: () => ({
    data: { agent: { name: "Worker" }, office: { state: "working", levelName: "Member" } },
    refresh: () => {},
  }),
  useHostNavigation: () => ({ linkProps: () => ({}) }),
}));

afterEach(() => {
  useStore.setState({ selectedId: null });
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
  const render = vi.fn((tab: string, id: string) => (
    <span>
      {tab}:{id}
    </span>
  ));
  try {
    useStore.setState({ selectedId: "worker" });
    act(() =>
      root.render(
        <AgentTabsProvider value={{ render }}>
          <AgentMonitor companyId="test" />
        </AgentTabsProvider>,
      ),
    );
    const tabs = element.querySelectorAll<HTMLButtonElement>('[role="tab"]');
    expect(
      Array.from(tabs)
        .slice(0, 2)
        .map((tab) => tab.textContent),
    ).toEqual(["ⓘInformation", "⌨Console"]);
    expect(render).toHaveBeenCalledWith("Information", "worker", expect.any(Function));
    act(() => tabs[1].click());
    expect(render).toHaveBeenCalledWith("Console", "worker", expect.any(Function));
    act(() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })));
    act(() => vi.advanceTimersByTime(250));
    expect(useStore.getState().selectedId).toBeNull();
  } finally {
    act(() => root.unmount());
    element.remove();
  }
});
