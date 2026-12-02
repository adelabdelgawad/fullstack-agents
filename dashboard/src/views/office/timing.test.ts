import { describe, expect, it } from "vitest";
import type { OfficeEmployee } from "./model";
import { bottlenecksOf, PoseClock } from "./timing";

const agent = (id: string, patch: Partial<OfficeEmployee> = {}): OfficeEmployee => ({
  id,
  name: id,
  role: "lead",
  cardKey: id,
  pose: "typing",
  bubble: "",
  cost: null,
  tokens: 0,
  pane: null,
  colour: 0,
  sessions: 1,
  total: 1,
  ...patch,
});

describe("time in state", () => {
  it("counts a new agent from its last activity and restarts when its state changes", () => {
    const clock = new PoseClock();
    expect(clock.stamp([agent("a", { pose: "waiting", since: 900 })], 1000).get("a")).toBe(900);
    expect(clock.stamp([agent("a", { pose: "waiting", since: 950 })], 1100).get("a")).toBe(900);
    expect(clock.stamp([agent("a", { pose: "typing", since: 1150 })], 1200).get("a")).toBe(1200);
    expect(clock.stamp([agent("b")], 1300).get("b")).toBe(1300);
  });
});

describe("bottlenecks", () => {
  it("list the agents held up longest first, one reason each, never the CTO", () => {
    const now = 10_000;
    const people = [
      agent("asking", { pose: "waiting" }),
      agent("blocked", { pose: "typing", since: now - 30, progress: { done: 1, total: 4, blocked: true } }),
      agent("quiet", { role: "helper", pose: "typing", since: now - 3600 }),
      agent("fine", { pose: "typing", since: now - 5 }),
      agent("cto", { pose: "waiting", fixed: true }),
    ];
    const entered = new Map([
      ["asking", now - 600],
      ["blocked", now - 120],
      ["cto", now - 9000],
    ]);
    expect(bottlenecksOf(people, entered, now)).toEqual([
      { id: "quiet", name: "quiet", reason: "No output for 60m", seconds: 3600 },
      { id: "asking", name: "asking", reason: "Waiting on you", seconds: 600 },
      { id: "blocked", name: "blocked", reason: "Task list blocked", seconds: 120 },
    ]);
    expect(bottlenecksOf(people, entered, now, 1)).toHaveLength(1);
  });
});
