import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { PaperclipHost, usePluginData, usePluginAction, type HostValue } from "../../../vendor/paperclip-office/sdk";
import { OfficeScene } from "../../../vendor/paperclip-office/src/ui/OfficeScene";
import { respondDecision } from "./adapter";
import { setApiNode } from "../../lib/api";

// Exercise the real scene lifecycle without requiring WebGL in jsdom.
vi.mock("../../../vendor/paperclip-office/vendor/munder-difflin/src/renderer/src/scene/office/OfficeFloor.js", () => ({
  OfficeFloor: () => null,
}));

let container: HTMLDivElement;
let root: Root;
beforeEach(() => {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  setApiNode("");
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Paperclip SDK shim", () => {
  it("keeps refresh stable and passes lookup parameters", () => {
    const refreshes: unknown[] = [];
    const get = vi.fn(() => ({ name: "Worker" }));
    const host: HostValue = { get, refresh: vi.fn(async () => {}), act: vi.fn(async () => {}), go: vi.fn() };
    function Probe() {
      const result = usePluginData("agent", { agentId: "worker" });
      refreshes.push(result.refresh);
      return <span>{String(result.loading)}</span>;
    }
    act(() =>
      root.render(
        <PaperclipHost value={host}>
          <Probe />
        </PaperclipHost>,
      ),
    );
    act(() =>
      root.render(
        <PaperclipHost value={host}>
          <Probe />
        </PaperclipHost>,
      ),
    );
    expect(refreshes[0]).toBe(refreshes[1]);
    expect(get).toHaveBeenCalledWith("agent", { agentId: "worker" });
  });

  it.each(["accept", "reject"])("sends %s through the action hook to herdr", async (action) => {
    const fetcher = vi.fn(async () => ({ ok: true, text: async () => '{"ok":true}' }));
    vi.stubGlobal("fetch", fetcher);
    const entries = [{ key: "ask", name: "Lead", card: "card", snippet: "Proceed?", updated: 1, host: "", pane: "%1" }];
    const host: HostValue = {
      get: () => undefined,
      refresh: async () => {},
      go: () => {},
      act: (_key, params) => respondDecision(entries, params),
    };
    let send!: ReturnType<typeof usePluginAction>;
    function Probe() {
      send = usePluginAction("respondDecision");
      return null;
    }
    act(() =>
      root.render(
        <PaperclipHost value={host}>
          <Probe />
        </PaperclipHost>,
      ),
    );
    await act(async () => {
      await send({ interactionId: "ask", action });
    });
    expect(fetcher).toHaveBeenCalledWith(
      "/api/herdr/send",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          pane: "%1",
          kind: "prompt",
          text: action === "accept" ? "Yes, go ahead" : "No, stop here",
        }),
      }),
    );
    fetcher.mockResolvedValueOnce({ ok: true, text: async () => '{"ok":false,"error":"offline"}' });
    await expect(send({ interactionId: "ask", action })).rejects.toThrow("offline");
  });

  it("restores Math.random when the upstream scene unmounts", () => {
    const random = Math.random;
    act(() => root.render(<OfficeScene companyId="test" data={undefined} />));
    expect(Math.random).not.toBe(random);
    act(() => root.render(null));
    expect(Math.random).toBe(random);
  });
});
