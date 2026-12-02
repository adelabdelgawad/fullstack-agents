import { describe, expect, it } from "vitest";
import { findAgents, scrollTarget, teamOf } from "./camera";
import type { Office, OfficeEmployee } from "./model";

const agent = (id: string, name: string, role: OfficeEmployee["role"], person?: string): OfficeEmployee => ({
  id,
  name,
  role,
  person,
  cardKey: "alpha",
  pose: "typing",
  bubble: "",
  cost: null,
  tokens: 0,
  pane: null,
  colour: 0,
  sessions: 1,
  total: 1,
});

const people = [
  agent("h1", "Explore auth", "helper"),
  agent("w1", "codex auth", "worker"),
  agent("alpha", "Auth rewrite", "lead"),
  agent("cto", "CTO", "lead", "Adel"),
];

describe("finding an agent", () => {
  it("matches every word in the name, leaders first", () => {
    expect(findAgents(people, "auth").map((item) => item.id)).toEqual(["alpha", "w1", "h1"]);
    expect(findAgents(people, "explore AUTH").map((item) => item.id)).toEqual(["h1"]);
    expect(findAgents(people, "  ")).toEqual([]);
  });

  it("finds the CTO by the person's name", () => {
    expect(findAgents(people, "adel").map((item) => item.id)).toEqual(["cto"]);
  });

  it("knows the team an agent sits in", () => {
    const office = { teams: [{ key: "alpha", employees: people.slice(0, 3) }] } as unknown as Office;
    expect(teamOf(office, "w1")).toBe("alpha");
    expect(teamOf(office, "nobody")).toBeNull();
  });
});

describe("flying to a desk", () => {
  it("centres the desk in the viewport, never scrolling past the top-left", () => {
    const desk = { x: 1000, y: 600, scale: 2 };
    expect(scrollTarget(desk, { left: 0, top: 80 }, { width: 800, height: 400 })).toEqual({ left: 656, top: 540 });
    expect(scrollTarget({ x: 10, y: 10, scale: 1 }, { left: 0, top: 0 }, { width: 800, height: 400 })).toEqual({
      left: 0,
      top: 0,
    });
  });
});
