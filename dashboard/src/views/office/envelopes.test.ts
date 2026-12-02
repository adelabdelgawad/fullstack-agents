import { describe, expect, it } from "vitest";
import type { Card, DashState, Session } from "../../lib/types";
import { Envelopes, FLIGHT_MS } from "./envelopes";
import { layoutOffice, officeOf, type OfficeLayout } from "./model";
import { Walks } from "./walk";

function card(key: string, helpers: string[] = []): Card {
  const lead: Session = { id: key, name: key, state: "working", action_running: true, action: "Bash build" };
  const now = [{ ...lead, agents: helpers.map((id) => ({ id, label: `Explore ${id}`, state: "running", at: 1 })) }];
  return { key, title: key, label: key, updated: 1, runs: [], now, sessions: [lead], needs_you: [], phase: "implement" };
}

const layout = (cards: Card[]): OfficeLayout =>
  layoutOffice(
    officeOf({ cards, waiting: [], still_open: [], history: [], session_panes: {}, repo: "/r", locks: {}, generated: 1 } as DashState),
    1400,
    800,
  );

const deskTop = (placed: OfficeLayout, id: string) => {
  const desk = placed.desks.find((item) => item.employee.id === id)!;
  return { x: desk.x + 28 * desk.scale, y: desk.y + 8 * desk.scale };
};

describe("handoff envelopes", () => {
  it("fly from the leader's desk to a new subagent's desk after it sets its desk down", () => {
    const walks = new Walks();
    const envelopes = new Envelopes();
    const before = layout([card("alpha")]);
    walks.update(before, "floor", 0);
    envelopes.update(before, "floor", 0);
    const after = layout([card("alpha", ["h1"])]);
    walks.update(after, "floor", 100);
    envelopes.update(after, "floor", 100, true, (id) => walks.arrivesAt(id));
    const lands = walks.arrivesAt("h1")!;
    expect(lands).toBeGreaterThan(100);
    expect(envelopes.inFlight(lands - 1)).toEqual({ envelopes: [], active: true });
    const [leaving] = envelopes.inFlight(lands + 1).envelopes;
    const from = deskTop(after, "alpha");
    expect(Math.abs(leaving.x - from.x)).toBeLessThan(2);
    const [late] = envelopes.inFlight(lands + FLIGHT_MS - 1).envelopes;
    const to = deskTop(after, "h1");
    expect(Math.hypot(late.x - to.x, late.y - to.y)).toBeLessThan(3);
    expect(envelopes.inFlight(lands + FLIGHT_MS)).toEqual({ envelopes: [], active: false });
  });

  it("send nothing for a new leader, the first view or reduced motion", () => {
    const envelopes = new Envelopes();
    envelopes.update(layout([card("alpha", ["h1"])]), "floor", 0);
    expect(envelopes.inFlight(10).active).toBe(false);
    envelopes.update(layout([card("alpha", ["h1"]), card("beta")]), "floor", 100);
    expect(envelopes.inFlight(110).active).toBe(false);
    envelopes.update(layout([card("alpha", ["h1", "h2"]), card("beta")]), "floor", 200, false);
    expect(envelopes.inFlight(210).active).toBe(false);
  });
});
