import { DashboardState } from "../../state/DashboardState";
// @vitest-environment jsdom
import { act } from "react-dom/test-utils";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fleetCompare, fleetMatches } from "../../lib/cards";
import type { Card, DashState } from "../../lib/types";
import { store } from "../../state";
import { AgentsActions, AgentsView } from "../AgentsView";
import { FleetTiles } from "./FleetTiles";
import { OrcCard } from "./OrcCard";
import { Orchestrators } from "./Orchestrators";
import { WorkerSquares } from "./Workers";

function card(patch: Partial<Card> = {}): Card {
  return {
    key: "k",
    title: "Search",
    label: "",
    tree: null,
    updated: 100,
    runs: [],
    now: [],
    sessions: [{ id: "s1", name: "lead", state: "idle", branch: "main" }],
    usage: null,
    needs_you: [],
    phase: "implement",
    steps: [],
    rounds: [],
    repo: "/home/u/repo",
    worktree: "",
    ...patch,
  };
}

function dash(cards: Card[] = []): DashState {
  return { cards, waiting: [], still_open: [], history: [], session_panes: {}, repo: "/repo", locks: {}, generated: 1 };
}

let root: Root;
let host: HTMLDivElement;

function render(node: React.ReactNode): HTMLElement {
  act(() => root.render(<DashboardState>{node}</DashboardState>));
  return host;
}

function renderPlan(plan: Record<string, unknown>): string {
  const state = dash();
  state.plan = plan;
  store.set({ state });
  return render(<FleetTiles />).innerHTML;
}

describe("fleet UI Python parity", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(Date, "now").mockReturnValue(2_000_000_000_000);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    localStorage.clear();
    store.set({
      state: dash(),
      openKey: null,
      tab2: "info",
      fleet: { filter: "all", sort: "stage", detailedCards: true, text: "", feed: true, tilesHidden: false, tpm: [] },
    });
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
  });

  // Session navigation
  it("selects a session and shows its action, open work and blockers", () => {
    const lead = {
      id: "b",
      name: "Beta",
      state: "working",
      action_running: true,
      action: "Compile",
      action_at: 1999999990,
      task_tracking: {
        items: [
          { status: "pending", title: "Build app" },
          { status: "done", title: "Old task" },
        ],
        session_state: { questions: [{ text: "Which build?" }] },
      },
    };
    const beta = card({ title: "Beta", key: "b", sessions: [lead], now: [lead] });
    store.set({ favOnly: false, state: dash([card(), beta]) });
    render(<AgentsView />);
    const click = (name: string) =>
      act(() =>
        Array.from(host.querySelectorAll<HTMLButtonElement>("[data-testid=sidebar-row-card]"))
          .find((row) => row.textContent?.includes(name))!
          .click(),
      );
    click("Search");
    click("Beta");
    const info = host.querySelector(".agent-info")!;
    expect(info.textContent).toContain("Working · 10s");
    for (const label of ["Compile", "Which build?", "Changes", "Lineage and usage", "Activity"])
      expect(info.textContent).toContain(label);
    expect(info.textContent).not.toContain("Old task");
    const tasks = host.querySelector("aside")!;
    for (const label of ["Build app", "Pending", "Old task", "Done", "1/2 done"])
      expect(tasks.textContent).toContain(label);
    const toggle = host.querySelector<HTMLButtonElement>('[aria-label="Tasks"]')!;
    act(() => toggle.click());
    expect(host.querySelector("aside")).toBeNull();
    act(() => toggle.click());
    click("Search");
    expect(host.textContent).not.toContain("Compile");
    expect(host.textContent).not.toContain("Old task");
  });

  it("renders T3 ages, badges and the working and settled shelves", () => {
    store.set({
      favOnly: false,
      state: dash([
        card({ updated: 1999999580, repo: "" }),
        card({ key: "busy", title: "Busy", sessions: [{ id: "run", name: "run", state: "working" }] }),
        card({ key: "wait", title: "Wait", updated: 1999999982, needs_you: ["Review"] }),
        card({ key: "end", title: "End", phase: "complete" }),
      ]),
    });
    render(<AgentsView />);
    const nav = host.querySelector("nav")!;
    expect(nav.textContent).toContain("7m");
    expect(nav.textContent).toContain("No project");
    expect(nav.textContent).toContain("Waiting18s");
    expect(nav.querySelector('[data-sidebar-row="busy"] [data-running-agent]')).toBeTruthy();
    expect(nav.querySelector("[data-testid=sidebar-working-header]")?.textContent).toBe("Working2");
    const settled = nav.querySelector<HTMLButtonElement>("[data-testid=sidebar-settled-shelf-toggle]")!;
    expect(settled.textContent).toBe("Settled1");
    expect(nav.querySelector('[data-sidebar-row="end"]')).toBeNull();
    act(() => settled.click());
    expect(nav.querySelector('[data-sidebar-row="end"]')?.textContent).toContain("Done");
    act(() => nav.querySelector<HTMLButtonElement>("[data-testid=sidebar-working-shelf-toggle]")!.click());
    expect(nav.querySelectorAll("[data-sidebar-section=working]")).toHaveLength(1);
  });

  it.each(["limited", "admin"])("gates console and workspace actions for %s", (role) => {
    document.documentElement.dataset.role = role;
    try {
      store.set({
        favOnly: false,
        state: dash([card()]),
        herdrData: { running: false, panes: [], tabs: [], workspaces: [], focused_pane_id: null },
      });
      render(<AgentsView />);
      const consoleButton = host.querySelector<HTMLButtonElement>(".agent-info h3 button");
      expect(!!consoleButton).toBe(role === "admin");
      expect(!!host.querySelector('[aria-label="New workspace"]')).toBe(role === "admin");
      expect(host.querySelector("#card-terminal")).toBeNull();
      if (consoleButton) {
        act(() => consoleButton.click());
        expect(host.querySelector("#card-terminal")).toBeTruthy();
      }
    } finally {
      delete document.documentElement.dataset.role;
      store.set({ herdrData: null });
    }
  });

  it("combines favourite and search filters and collapses after mobile selection", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    try {
      store.set({ favOnly: false, state: dash([card({ favourite: true }), card({ title: "Other", key: "b" })]) });
      render(<AgentsView />);
      act(() => host.querySelector<HTMLButtonElement>('[title="Favourites only"]')!.click());
      expect(host.querySelectorAll("[data-testid=sidebar-row-card]")).toHaveLength(1);
      const input = host.querySelector("input")!;
      const search = (value: string) =>
        act(() => {
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, value);
          input.dispatchEvent(new Event("input", { bubbles: true }));
        });
      search("Other");
      expect(host.textContent).toContain("No matching");
      search("Search");
      act(() => host.querySelector<HTMLButtonElement>("[data-testid=sidebar-row-card]")!.click());
      expect(host.querySelector("nav")).toBeNull();
      act(() => host.querySelector<HTMLButtonElement>('[aria-label="Sessions"]')!.click());
      expect(host.querySelector("nav")).toBeTruthy();
    } finally {
      vi.unstubAllGlobals();
      store.set({ favOnly: false });
    }
  });
  it("orchestrator_card_shows_context_compactions_cost_and_git", () => {
    const usage = {
      fill: 0.93,
      context: 930_000,
      window: 1_000_000,
      model: "claude-opus-5-5",
      compactions: 2,
      cost: 12.5,
      tokens: 3_000_000,
      blowout: true,
    };
    const html = render(
      <OrcCard
        card={card({ usage, tree: { branch: "feat/search", dirty: 4 }, worktree: "/home/u/wt", phase: "Build" })}
      />,
    ).innerHTML;
    for (const text of [
      "orc st-idle blowout",
      '<span class="bad">93%</span>',
      ">2×<",
      "$12.50",
      "feat/search",
      "4 modified",
      ">worktree<",
      "orchestrator · claude",
    ])
      expect(html).toContain(text);
  });

  it("waiting_orchestrator_offers_respond", () => {
    const waiting = card({
      needs_you: ["stalled"],
      sessions: [{ id: "s1", name: "lead", state: "waiting", branch: "main" }],
      now: [{ id: "s1", name: "lead", state: "waiting" }],
    });
    const html = render(<OrcCard card={waiting} />).innerHTML;
    expect(html).toContain("Waiting · needs you");
    expect(html).toContain('data-respond="k"');
  });

  it("unknown_price_renders_dash_not_zero", () => {
    const usage = { fill: 0.1, context: 1, window: 10, model: "gpt-x", compactions: 0, cost: null, tokens: 5 };
    const html = render(<OrcCard card={card({ usage })} />).innerHTML;
    expect(html).toContain("<b>—</b>");
    expect(html).not.toContain("$0");
  });

  it("plan_progress_comes_from_task_file", () => {
    const task = { title: "Ship search", completed: 2, total: 5, items: [{ status: "in_progress", title: "Index" }] };
    const html = render(
      <OrcCard card={card({ sessions: [{ id: "s1", name: "lead", state: "working", task_tracking: task }] })} />,
    ).innerHTML;
    expect(html).toContain("Ship search · Index");
    expect(html).toContain("<b>2/5</b>");
  });

  it("puts waiting work above newer active work and opens the right controls", () => {
    const running = card({
      key: "live",
      updated: 500,
      phase: "complete",
      sessions: [{ id: "live", name: "build", state: "working" }],
    });
    const waiting = card({
      key: "ask",
      phase: "review",
      now: [{ id: "s1", name: "review", state: "waiting", question: "Ship it?" }],
    });
    const fleet = { ...store.get().fleet, sort: "priority", detailedCards: false };
    const cards = [running, waiting].sort((a, b) => fleetCompare(a, b, fleet));
    store.set({ state: { ...dash(cards), session_panes: { s1: "pane1" } }, fleet });
    render(<Orchestrators cards={cards} />);
    const rows = host.querySelectorAll(".queue-row");
    expect(rows[0].textContent).toContain("Ship it?");
    expect(rows[1].textContent).toContain("Running");
    expect(rows[1].textContent).not.toContain("Done");
    act(() => rows[0].querySelector<HTMLButtonElement>(".queue-terminal")!.click());
    expect(store.get()).toMatchObject({ openKey: "ask", tab2: "terminal" });
    act(() => rows[1].querySelector<HTMLButtonElement>(".queue-info")!.click());
    expect(store.get()).toMatchObject({ openKey: "live", tab2: "info" });
    act(() => store.set({ state: dash(cards) }));
    expect(rows[0].querySelector(".queue-terminal")?.textContent).toBe("Review");
  });

  it("sidebar_counts_and_selection", () => {
    const cards = [card({ key: "a", phase: "review" }), card({ key: "b" })];
    store.set({ state: dash(cards), openKey: "b" });
    const html = render(<Orchestrators cards={cards} />).innerHTML;
    expect(html).toContain("0 running · 1 waiting · 0 stale");
    expect(host.querySelector('[data-orc="b"]')?.getAttribute("aria-current")).toBe("true");
  });

  it("squares_colour_by_model_and_mark_failures", () => {
    const runs = ["done", "failed", "running"].map((state, index) => ({
      id: `implement-${index}`,
      mode: "implement",
      unit: `u${index}`,
      state,
      model: "gpt-5.6-sol",
      cause: state === "failed" ? "error: x" : "",
    }));
    const current = [
      {
        id: "s1",
        name: "lead",
        state: "working",
        agents: [{ id: "a1", state: "running", model: "claude-sonnet-5-5", label: "reviewer" }],
      },
    ];
    const html = render(<WorkerSquares card={card({ runs, now: current })} />).innerHTML;
    expect(html.match(/class="sq /g)?.length).toEqual(4);
    expect(html).toContain("sq m-gpt failed");
    expect(html).toContain("sq m-sonnet running");
    expect(html).toContain("error: x");
  });

  it("plan_tile_shows_each_window_and_warns_when_high", () => {
    let html = renderPlan({
      claude: {
        plan: "team",
        windows: [
          { name: "5 h", pct: 14, resets_at: "" },
          { name: "week", pct: 92, resets_at: "" },
        ],
      },
    });
    expect(html).toContain("ft plan bad");
    expect(html).toContain("<b>14%</b>");
    expect(html).toContain("<b>92%</b>");
    expect(html).toContain("Claude team");
    html = renderPlan({ claude: { error: "no Claude login found" } });
    expect(html).toContain("no Claude login");
    html = renderPlan({
      codex: {
        plan: "plus",
        windows: [{ name: "week", pct: 100, resets_at: "" }],
        credits: { balance: 59210.4, unlimited: false },
      },
    });
    expect(html).toContain("plan-credits on");
    expect(html).toContain("on credits · 59,210 left");
    html = renderPlan({ claude: { plan: "team", windows: [{ name: "5 h", pct: null, resets_at: "" }] } });
    expect(html).toContain("<b>—</b>");
  });

  it("shows the remaining Codex balance on the first line", () => {
    renderPlan({
      codex: {
        plan: "plus",
        windows: [{ name: "week", pct: 80, resets_at: "" }],
        credits: { balance: 59210, unlimited: false },
      },
    });
    const balance = host.querySelector(".ft.plan .usage-frame > .ft-l .credit-balance");
    expect(balance?.textContent).toBe("59k left");
    expect(balance?.getAttribute("aria-label")).toBe("Remaining credits: 59,210");
  });

  it("grok_tile_shows_spend_without_percentages", () => {
    renderPlan({
      grok: {
        plan: "xAI",
        spend: [
          { name: "today", cost: 0, tokens: 0 },
          { name: "7 days", cost: 13.12, tokens: 19_537_829 },
        ],
        last_at: 0,
      },
    });
    const grokTile = [...host.querySelectorAll<HTMLElement>(".ft.plan")].find(
      (tile) => tile.querySelector(".ft-l")?.textContent === "Grok · xAI",
    );
    const html = grokTile?.outerHTML ?? "";
    expect(html).toContain("Grok · xAI");
    expect(html).toContain("19.5M");
    expect(html).toContain("$13.12");
    expect(html).toContain('href="https://grok.com" target="_blank" rel="noopener noreferrer"');
    expect(grokTile?.textContent).not.toContain("%");
  });

  it("summary and filters remain accessible in Agents options without a toolbar", () => {
    const state = dash();
    state.totals = { live: 2 };
    store.set({ state });
    let html = render(
      <>
        <AgentsActions />
        <Orchestrators cards={[]} />
      </>,
    ).innerHTML;
    expect(html).toContain('id="fleet-tiles"');
    expect(host.querySelector(".fleet-toolbar, #fleet-top .fcount")).toBeNull();
    for (const selector of ["#fsort", "#ftiles", "#ftext", "[aria-label='Filter by status']"]) {
      expect(host.querySelector(selector)).not.toBeNull();
    }
    expect(html).toContain('aria-expanded="true" aria-controls="fleet-tiles"');
    expect(html).toContain("Hide summary");
    act(() => host.querySelector<HTMLButtonElement>("#ftiles")!.click());
    html = host.innerHTML;
    expect(html).not.toContain("fleet-tiles");
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain("Show summary");
  });

  it("squares_empty_without_workers", () => {
    expect(render(<WorkerSquares card={card()} />).innerHTML).toEqual("");
  });

  it("filters_select_blowouts_and_text", () => {
    const hot = card({ key: "hot", usage: { blowout: true, model: "claude-opus-5-5" } });
    const cold = card({ key: "cold", title: "Other", usage: { blowout: false, model: "x" } });
    expect(
      [hot, cold]
        .filter((value) => fleetMatches(value, { filter: "blowouts", sort: "stage", text: "" }))
        .map(({ key }) => key),
    ).toEqual(["hot"]);
    expect(
      [hot, cold]
        .filter((value) => fleetMatches(value, { filter: "all", sort: "stage", text: "oth" }))
        .map(({ key }) => key),
    ).toEqual(["cold"]);
  });

  it("cost_sort_puts_most_expensive_first", () => {
    const cards = [card({ key: "a", usage: { cost: 1 } }), card({ key: "b", usage: { cost: 9 } }), card({ key: "c" })];
    expect(
      cards.sort((a, b) => fleetCompare(a, b, { filter: "all", text: "", sort: "cost" })).map(({ key }) => key),
    ).toEqual(["b", "a", "c"]);
  });
});
