import { stuckOf, type OfficeEmployee, type OfficePose } from "./model";

/**
 * When each agent entered the state it is in now. The dashboard state carries only an agent's last activity, so the
 * clock watches poses change: an agent seen for the first time counts from its last activity (else from now).
 */
export class PoseClock {
  private seen = new Map<string, { pose: OfficePose; at: number }>();

  stamp(employees: OfficeEmployee[], now: number): Map<string, number> {
    const out = new Map<string, number>();
    for (const employee of employees) {
      const before = this.seen.get(employee.id);
      const at = !before ? Math.min(now, employee.since ?? now) : before.pose === employee.pose ? before.at : now;
      this.seen.set(employee.id, { pose: employee.pose, at });
      out.set(employee.id, at);
    }
    for (const id of this.seen.keys()) if (!out.has(id)) this.seen.delete(id);
    return out;
  }
}

export interface Bottleneck {
  id: string;
  name: string;
  reason: string;
  /** How long it has been held up, in seconds. */
  seconds: number;
}

/** What holds an agent up, most pressing first: a question for you, a blocked task list, no output or open tasks. */
function holdUp(employee: OfficeEmployee, entered: number, now: number): Omit<Bottleneck, "id" | "name"> | null {
  if (employee.pose === "waiting") return { reason: "Waiting on you", seconds: now - entered };
  if (employee.role === "lead" && employee.progress?.blocked) return { reason: "Task list blocked", seconds: now - entered };
  const stuck = stuckOf(employee, now);
  if (stuck) return { reason: stuck, seconds: now - (employee.since ?? entered) };
  return null;
}

/** Agents held up the longest, one entry each. `entered` comes from PoseClock.stamp. */
export function bottlenecksOf(
  employees: OfficeEmployee[],
  entered: Map<string, number>,
  now: number,
  limit = 5,
): Bottleneck[] {
  return employees
    .filter((employee) => !employee.fixed)
    .flatMap((employee) => {
      const found = holdUp(employee, entered.get(employee.id) ?? now, now);
      return found ? [{ id: employee.id, name: employee.name, ...found, seconds: Math.max(0, found.seconds) }] : [];
    })
    .sort((a, b) => b.seconds - a.seconds)
    .slice(0, limit);
}
