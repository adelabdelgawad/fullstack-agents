// @vitest-environment jsdom
import { expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import type { OfficeData } from "../../../vendor/paperclip-office/src/shared/office";

vi.mock("./PaperclipRoster", () => ({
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

it("filters to favourite sessions and opens the session menu on right-click", async () => {
  const { RosterSidebar } = await vi.importActual<typeof import("./PaperclipRoster")>("./PaperclipRoster");
  const { AGENT_MENU_EVENT } = await import("./Character");
  const agent = (id: string, chief = false) =>
    ({ id, name: id, role: "lead", department: "Local host", state: "idle", isChief: chief, issue: null }) as unknown as OfficeData["agents"][number];
  const data = { agents: [agent("cto", true), agent("fav"), agent("other")] } as unknown as OfficeData;
  const element = document.createElement("div");
  document.body.append(element);
  const root = createRoot(element);
  localStorage.removeItem("office:roster:fav-only");
  act(() => root.render(<RosterSidebar data={data} isFavourite={(a) => a.id === "fav"} />));
  const names = () => Array.from(element.querySelectorAll("span"), (s) => s.textContent).filter((t) => ["cto", "fav", "other"].includes(t!));
  expect(names()).toEqual(["cto", "fav", "other"]);
  const marked = Array.from(element.querySelectorAll('[aria-label="Favourite"]'), (s) => s.parentElement!.textContent);
  expect(marked).toEqual(["lead★"]); // only the favourite row, on its role line
  const star = element.querySelector<HTMLButtonElement>('button[aria-label="Favourites only"]')!;
  act(() => star.click());
  expect(star.getAttribute("aria-pressed")).toBe("true");
  expect(names()).toEqual(["cto", "fav"]);
  const seen: string[] = [];
  const listen = (event: Event) => seen.push((event as CustomEvent).detail.agentId);
  window.addEventListener(AGENT_MENU_EVENT, listen);
  const row = Array.from(element.querySelectorAll("span")).find((s) => s.textContent === "fav")!; // the event bubbles to the row
  act(() => row.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 5, clientY: 6 })));
  window.removeEventListener(AGENT_MENU_EVENT, listen);
  expect(seen).toEqual(["fav"]);
  act(() => root.unmount());
  element.remove();
});
