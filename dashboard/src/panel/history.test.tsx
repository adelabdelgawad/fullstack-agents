import { DashboardState } from "../state/DashboardState";
// @vitest-environment jsdom
import { act } from "react-dom/test-utils";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Card } from "../lib/types";
import { HistoryTab, type SessionHistory } from "./HistoryTab";

const now = 2_000_000_000;
const card: Card = {
  key: "k",
  title: "Search",
  updated: now,
  runs: [],
  now: [],
  sessions: [{ id: "lead-1", name: "lead", state: "working" }],
  usage: { fill: 0.42 },
  needs_you: [],
  steps: [],
} as unknown as Card;

const payload: SessionHistory = {
  turns: [
    {
      prompt: "Fix the login page",
      model: "claude-opus-5-5",
      state: "answered",
      tokens: 2200,
      cost: 0.012,
      fill: 0.1,
      compactions: 0,
      started: now - 600,
      updated: now - 540,
    },
    {
      prompt: "Long refactor",
      model: "claude-opus-5-5",
      state: "interrupted",
      tokens: 5000,
      cost: 0.03,
      fill: 0.3,
      compactions: 1,
      started: now - 300,
      updated: now - 120,
    },
  ],
  totals: { turns: 2, tokens: 7200, cost: 0.042, compactions: 1, interrupted: 1 },
};

let root: Root;
let host: HTMLDivElement;

beforeEach(() => {
  vi.spyOn(Date, "now").mockReturnValue(now * 1000);
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.restoreAllMocks();
});

async function renderWith(response: Promise<Response>): Promise<ReturnType<typeof vi.fn>> {
  const fetchMock = vi.fn(() => response);
  vi.stubGlobal("fetch", fetchMock);
  await act(async () => {
    root.render(
      <DashboardState>
        <HistoryTab card={card} />
      </DashboardState>,
    );
    await Promise.resolve();
  });
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
  return fetchMock;
}

describe("session History tab", () => {
  it("asks for this session's history and renders totals and one row per prompt, newest first", async () => {
    const fetchMock = await renderWith(Promise.resolve(new Response(JSON.stringify(payload))));
    expect(fetchMock.mock.calls[0][0]).toBe("/api/session-history?sid=lead-1");
    const tiles = [...host.querySelectorAll(".history-stats > div")].map((t) => t.textContent);
    expect(tiles).toContain("Prompts2");
    expect(tiles).toContain("Context42%");
    expect(tiles).toContain("Interrupted1");
    const cards = [...host.querySelectorAll(".turn-card")];
    expect(cards.map((c) => c.querySelector(".turn-card-prompt")?.textContent)).toEqual([
      "Long refactor",
      "Fix the login page",
    ]);
    expect(cards[0].className).toContain("is-interrupted");
    expect(cards[0].querySelector(".turn-card-facts")?.textContent).toContain("1 compaction");
    expect(cards[1].querySelector(".turn-card-facts")?.textContent).toContain("took 1 min");
    expect(host.querySelector(".history table")).toBeNull();
  });

  it("says so when the server cannot read the session", async () => {
    await renderWith(Promise.resolve(new Response("unknown session", { status: 404 })));
    expect(host.textContent).toContain("History is not available");
  });
});

describe("History list", () => {
  it("opens a finished session's prompts under its row when it has no live card", async () => {
    const { store } = await import("../state");
    const { HistoryView } = await import("../views/HistoryView");
    const fetchMock = vi.fn((_url: string) => Promise.resolve(new Response(JSON.stringify(payload))));
    vi.stubGlobal("fetch", fetchMock);
    store.set({
      state: {
        cards: [],
        history: [
          {
            id: "done-1",
            name: "ivr-resource-model-handoff",
            model: "claude-opus-5-5",
            state: "quiet",
            branch: "dev",
            tokens: 1,
            cost: 1,
            fill: 0.2,
            compactions: 0,
            updated: now,
          },
        ],
      },
    } as never);
    await act(async () => {
      root.render(
        <DashboardState>
          <HistoryView />
        </DashboardState>,
      );
      await Promise.resolve();
    });
    const row = host.querySelector('tr[data-hsid="done-1"]') as HTMLElement;
    await act(async () => {
      row.click();
      await new Promise((r) => setTimeout(r, 0));
    });
    expect(row.getAttribute("aria-expanded")).toBe("true");
    expect(fetchMock.mock.calls.some((call) => String(call[0]) === "/api/session-history?sid=done-1")).toBe(true);
    expect(host.querySelector(".history-turns")?.textContent).toContain("Fix the login page");
  });
});

describe("History subagents and earlier sessions", () => {
  const entry = (id: string, extra: Record<string, unknown> = {}) => ({
    id,
    name: id,
    model: "claude-opus-5-5",
    state: "idle",
    branch: "main",
    tokens: 1,
    cost: 0,
    fill: 0,
    compactions: 0,
    updated: now,
    ...extra,
  });

  it("nests a session's subagents under it and opens a subagent's own prompts", async () => {
    const { store } = await import("../state");
    const { HistoryView } = await import("../views/HistoryView");
    const fetchMock = vi.fn((_url: string) => Promise.resolve(new Response(JSON.stringify(payload))));
    vi.stubGlobal("fetch", fetchMock);
    store.set({
      state: { cards: [], history: [entry("lead-9"), entry("sub-1", { parent: "lead-9", name: "test-runner · Run" })] },
    } as never);
    await act(async () => {
      root.render(
        <DashboardState>
          <HistoryView />
        </DashboardState>,
      );
      await Promise.resolve();
    });
    expect(host.querySelector('tr[data-hsid="sub-1"]')).toBeNull();
    const toggle = host.querySelector(".history-subs-toggle") as HTMLElement;
    expect(toggle.textContent).toBe("▸ 1 subagent");
    await act(async () => toggle.click());
    const sub = host.querySelector('tr[data-hsid="sub-1"]') as HTMLElement;
    expect(sub.className).toBe("history-sub");
    await act(async () => {
      sub.click();
      await new Promise((r) => setTimeout(r, 0));
    });
    expect(fetchMock.mock.calls.map((c) => String(c[0]))).toContain("/api/session-history?sid=lead-9&agent=sub-1");
  });

  it("the card's History tab shows its facts and totals, then prompts, then its subagents and the sessions it continued", async () => {
    const { store } = await import("../state");
    const fetchMock = vi.fn((_url: string) => Promise.resolve(new Response(JSON.stringify(payload))));
    vi.stubGlobal("fetch", fetchMock);
    store.set({
      state: {
        cards: [],
        history: [
          entry("lead-1", { previous: "lead-0" }),
          entry("own-sub", { parent: "lead-1" }),
          entry("lead-0", { previous: "lead-x" }),
          entry("old-sub", { parent: "lead-0" }),
          entry("other", {}),
        ],
      },
    } as never);
    await act(async () => {
      root.render(
        <DashboardState>
          <HistoryTab card={card} />
        </DashboardState>,
      );
      await new Promise((r) => setTimeout(r, 0));
    });
    const ids = [...host.querySelectorAll("tr[data-hsid]")].map((r) => r.getAttribute("data-hsid"));
    expect(ids).toEqual(["own-sub", "lead-0", "old-sub"]);
    const parts = [...host.querySelectorAll(".history-stats, .turn-cards, .history, section h4")];
    expect(parts.map((el) => el.className || el.textContent)).toEqual([
      "history-stats",
      "turn-cards",
      "Subagents (1)",
      "history",
      "Earlier sessions (1)",
      "history",
    ]);
    const facts = [...host.querySelectorAll(".history-stats dt")].map((dt) => dt.textContent);
    expect(facts.slice(0, 4)).toEqual(["Model", "State", "Branch", "Updated"]);
    expect(host.querySelector(".history-stats > div")?.className).toBe("wide");
    expect(host.querySelector(".history-stats")?.textContent).toContain("Branchmain");
    const sessions = host.querySelector('section[aria-label="Earlier sessions"]') as HTMLElement;
    expect(sessions.querySelectorAll("th")).toHaveLength(9);
    expect(host.querySelector('tr[data-hsid="other"]')).toBeNull();
  });
});
