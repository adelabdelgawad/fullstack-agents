// @vitest-environment jsdom
import { expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import type { OfficeData } from "../../../vendor/paperclip-office/src/shared/office";

vi.mock("../../../vendor/paperclip-office/src/ui/RosterSidebar", () => ({
  ROSTER_WIDTH: 220,
  RosterSidebar: ({ data }: { data: OfficeData | null }) => (
    <ul>{data?.agents.map((agent) => <li key={agent.id}>{agent.name}</li>)}</ul>
  ),
}));

it("lists sessions and the CTO, not their sub-sessions", async () => {
  const { RosterSidebar } = await import("./RosterSidebar");
  const agent = (id: string, role: string) => ({ id, name: id, role }) as OfficeData["agents"][number];
  const data = { agents: [agent("cto", "lead"), agent("s1", "lead"), agent("w1", "worker"), agent("h1", "helper")] };
  const element = document.createElement("div");
  const root = createRoot(element);
  act(() => root.render(<RosterSidebar data={data as OfficeData} bubblesOn onToggleBubbles={() => {}} />));
  expect(Array.from(element.querySelectorAll("li"), (li) => li.textContent)).toEqual(["cto", "s1"]);
  act(() => root.unmount());
});
