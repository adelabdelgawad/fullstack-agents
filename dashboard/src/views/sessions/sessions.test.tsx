import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";
import type { Card, DashState, Session } from "../../lib/types";
import { DashboardState } from "../../state/DashboardState";
import { store } from "../../state";
import { Sessions } from "./Sessions";
import { sessionRows, groups, openWork } from "./sessionStatus";

function card(id: string, state = "working", repo?: string): Card {
  return {
    key: id,
    repo,
    updated: 1,
    phase: "implement",
    sessions: [{ id, name: id, state }],
    now: [],
    runs: [],
    needs_you: [],
  };
}

describe("Sessions", () => {
  it("groups by repo or key, searches and classifies all four states", () => {
    const rows = sessionRows([
      card("a", "working", "project"),
      card("b", "quiet", "project"),
      card("c", "idle"),
      card("d", "waiting"),
    ]);
    expect(rows.map((r) => r.status)).toEqual(["Working", "Stale", "Done", "Waiting"]);
    expect([...groups(rows, "All", "").keys()]).toEqual(["project", "c", "d"]);
    expect(groups(rows, "Working", "PROJECT").get("project")).toEqual([rows[0]]);
    expect(groups(rows, "Waiting on you", "").size).toBe(0);
  });
  it("prioritizes every open user question over working and excludes closed tasks and blockers", () => {
    const c = card("a");
    c.sessions[0].task_tracking = {
      items: [{ status: "done" }, { status: "skipped" }, { status: "canceled" }, { status: "in_progress" }],
      blockers: {
        B1: { kind: "worker", status: "open" },
        B2: { kind: "user", text: "first", status: "open" },
        B3: { kind: "user", status: "resolved" },
        B4: { kind: "user", text: "second", status: "open" },
      },
    };
    const rows = sessionRows([c, card("b", "waiting")]);
    expect(rows[0].status).toBe("Waiting on you");
    expect(rows[0].questions.map((q) => q.text)).toEqual(["first", "second"]);
    expect(rows[0].blockers.map((b) => b.kind)).toEqual(["user", "user", "worker"]);
    expect(rows[0].tasks).toEqual([{ status: "in_progress" }]);
    expect([...groups(rows, "Waiting on you", "").values()].flat()).toEqual([rows[0]]);
    expect(openWork({} as Session).tasks).toEqual([]);
  });
  it("requests only the selected thread and reads the latest commit without writes", async () => {
    const calls = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input);
      return new Response(
        url.includes("/diff?")
          ? "example diff"
          : JSON.stringify(
              url.includes("changes")
                ? { commits: [{ sha: "abc", subject: "subject" }] }
                : url.includes("files")
                  ? [{ path: "a b" }]
                  : url.includes("conversation")
                    ? { messages: [{ role: "tool", text: "Read file" }] }
                    : { turns: [], totals: { turns: 1, tokens: 3 } },
            ),
      );
    });
    vi.stubGlobal("fetch", calls);
    vi.stubGlobal("innerWidth", 1440);
    const el = document.createElement("div");
    const root = createRoot(el);
    const before = store.get();
    try {
      store.set({ state: { cards: [card("first"), card("second")] } as DashState });
      await act(async () =>
        root.render(
          <DashboardState>
            <Sessions />
          </DashboardState>,
        ),
      );
      expect(calls).not.toHaveBeenCalled();
      await act(async () => el.querySelectorAll<HTMLButtonElement>(".session-row")[1].click());
      expect(el.textContent).toContain("example diff");
      expect(el.textContent).toContain("Read file");
      const urls = calls.mock.calls.map(([url]) => String(url));
      expect(urls).toContain("/api/session-history?sid=second");
      expect(urls).toContain("/api/diff?key=second&ref=abc&path=a+b");
      expect(urls.join(" ")).not.toContain("first");
      expect(calls.mock.calls.every(([, init]) => (init?.method ?? "GET") === "GET")).toBe(true);
    } finally {
      act(() => root.unmount());
      store.set(before);
      vi.unstubAllGlobals();
    }
  });
});
