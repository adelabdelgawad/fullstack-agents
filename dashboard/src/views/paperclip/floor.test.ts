import { expect, it } from "vitest";
import type { OfficeAgent } from "../../../vendor/paperclip-office/src/shared/office";
import { officeDataOf } from "./adapter";
import { deskCapacity, sceneDepartments } from "./sceneBridge";

it("pads a department to whole pods with a free desk, so it grows a pod only when the last one fills", () => {
  expect([0, 1, 4, 5, 8, 9].map((n) => deskCapacity(n, 4))).toEqual([0, 5, 5, 9, 9, 13]);
  expect(deskCapacity(3, 2)).toBe(5);
});

it("keeps the floor's desk counts stable while sessions arrive within a pod", () => {
  const counts = (n: number) => {
    const data = officeDataOf([]);
    const agent = (id: string, chief: boolean) =>
      ({ id, name: id, role: "lead", title: id, reportsTo: chief ? null : "cto", department: chief ? "CTO" : "Local host", isChief: chief, state: "idle" }) as unknown as OfficeAgent;
    const agents = [agent("cto", true), ...Array.from({ length: n }, (_, i) => agent(`s${i}`, false))];
    return sceneDepartments({ ...data, agents }).map((d) => d.agentIds.length);
  };
  expect(counts(1)).toEqual(counts(3));
  expect(counts(4)).not.toEqual(counts(5));
});
