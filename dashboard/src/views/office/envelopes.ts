import type { OfficeLayout, PlacedDesk } from "./model";
import type { Point } from "./walk";

/** An envelope in flight from a leader's desk to the worker it just handed a task to. */
export interface Envelope extends Point {
  scale: number;
}

interface Flight {
  from: Point;
  to: Point;
  start: number;
  scale: number;
}

export const FLIGHT_MS = 1400;

/** The top of a desk's monitor, where an envelope leaves and lands. */
function topOf(desk: PlacedDesk): Point {
  return { x: desk.x + 28 * desk.scale, y: desk.y + 8 * desk.scale };
}

/** The leader who handed this agent its work: the one that lists it in its reports, else its session's leader. */
function leaderOf(layout: OfficeLayout, desk: PlacedDesk): PlacedDesk | undefined {
  const leads = layout.desks.filter((item) => item.employee.role === "lead" && !item.employee.fixed);
  return (
    leads.find((item) => item.employee.reports?.some((report) => report.id === desk.employee.id)) ||
    leads.find((item) => item.employee.cardKey === desk.employee.cardKey)
  );
}

/**
 * Handoffs made visible: when a worker or subagent starts, its leader sends it an envelope that arcs from the leader's
 * desk to the new desk once that desk is set down. A new view (zoom or resize) or reduced motion sends none.
 */
export class Envelopes {
  private known = new Set<string>();
  private flights = new Map<string, Flight>();
  private view = "";

  /** `arrivesAt` says when a newcomer sets its desk down (Walks.arrivesAt); the envelope leaves then. */
  update(
    layout: OfficeLayout,
    view: string,
    now: number,
    animate = true,
    arrivesAt: (id: string) => number | null = () => null,
  ): void {
    const fresh = view !== this.view;
    this.view = view;
    if (fresh) this.flights.clear();
    const ids = new Set(layout.desks.map((desk) => desk.employee.id));
    for (const desk of layout.desks) {
      const { id, role } = desk.employee;
      if (this.known.has(id)) continue;
      this.known.add(id);
      if (fresh || !animate || role === "lead") continue;
      const leader = leaderOf(layout, desk);
      if (!leader) continue;
      const start = Math.max(now, arrivesAt(id) ?? now);
      this.flights.set(id, { from: topOf(leader), to: topOf(desk), start, scale: leader.scale });
    }
    for (const id of this.known) if (!ids.has(id)) this.known.delete(id);
    for (const id of this.flights.keys()) if (!ids.has(id)) this.flights.delete(id);
  }

  /** Envelopes in the air right now; landed ones are dropped. Flights still waiting for a desk count as active. */
  inFlight(now: number): { envelopes: Envelope[]; active: boolean } {
    const envelopes: Envelope[] = [];
    for (const [id, flight] of this.flights) {
      const t = (now - flight.start) / FLIGHT_MS;
      if (t >= 1) {
        this.flights.delete(id);
        continue;
      }
      if (t < 0) continue;
      const { from, to } = flight;
      // A shallow arc over the floor: higher for a longer throw.
      const lift = Math.min(60, Math.hypot(to.x - from.x, to.y - from.y) / 3) * 4 * t * (1 - t);
      envelopes.push({ x: from.x + (to.x - from.x) * t, y: from.y + (to.y - from.y) * t - lift, scale: flight.scale });
    }
    return { envelopes, active: this.flights.size > 0 };
  }
}
