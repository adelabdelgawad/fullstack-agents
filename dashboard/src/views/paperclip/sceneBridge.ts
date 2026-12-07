// Dashboard layer over Paperclip's scene bridge. The generated floor draws one desk per department member, and
// OfficeScene keys the whole floor on those counts, so every session or subagent arriving or leaving rebuilt the
// Pixi app: the floor flickered and nobody walked. Departments are padded to whole pods with at least one free
// desk, so the map (and the floor's key) changes only when a department needs another pod; agents in between are
// added to and removed from the live floor, which walks them in and out of the door.
import { DEFAULT_SPEC } from "../../../vendor/paperclip-office/src/layout/spec";
import type { OfficeData } from "../../../vendor/paperclip-office/src/shared/office";
import { sceneDepartments as upstreamDepartments } from "../../../vendor/paperclip-office/src/ui/scene-bridge";

export * from "../../../vendor/paperclip-office/src/ui/scene-bridge";

/** Desks for a department of `headcount`: the lead desk plus whole pods, always one free. */
export function deskCapacity(headcount: number, podSize: number): number {
  return headcount > 0 ? 1 + podSize * Math.ceil(headcount / podSize) : 0;
}

export function sceneDepartments(data: OfficeData): { name: string; agentIds: string[] }[] {
  const podSize = data.layout?.spec?.podSize ?? DEFAULT_SPEC.podSize;
  return upstreamDepartments(data).map(({ name, agentIds }) => ({
    name,
    agentIds: [
      ...agentIds,
      ...Array.from({ length: deskCapacity(agentIds.length, podSize) - agentIds.length }, (_, i) => `${name}#free-desk-${i}`),
    ],
  }));
}
