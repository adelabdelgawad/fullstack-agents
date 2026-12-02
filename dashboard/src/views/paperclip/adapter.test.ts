import { describe, expect, it } from "vitest";
import type { Card, DashState } from "../../lib/types";
import { CTO_ID, type OfficeEmployee, type OfficeHost, type OfficePose } from "../office/model";
import { agentDetailOf, decisionItemOf, decisionsOf, handoffsOf, officeAgentOf, officeDataOf } from "./adapter";

const employee: OfficeEmployee = {
  id: "worker",
  name: "Worker",
  role: "worker",
  cardKey: "card",
  pose: "typing",
  bubble: "Implementing",
  cost: 1.25,
  tokens: 42,
  pane: null,
  colour: 0,
  sessions: 1,
  total: 1,
  since: 100,
};
function host(id = "", label = "Local host"): OfficeHost {
  const card: Card = {
    key: "card",
    label: "Team",
    updated: 1,
    runs: [],
    now: [],
    sessions: [{ id: "lead", name: "Lead", state: "working" }],
    needs_you: [],
    phase: "implement",
  };
  const state: DashState = {
    cards: [card],
    waiting: [],
    still_open: [],
    history: [],
    session_panes: {},
    repo: "/repo",
    locks: {},
    generated: 1,
  };
  return { id, label, state };
}

describe("Paperclip adapter", () => {
  it("uses a seated, uncluttered floor and accepts the measured aspect", () => {
    const data = officeDataOf([host()], [], 1000, 2.4);
    expect(data.settings).toMatchObject({
      theme: "free",
      idleRoaming: "off",
      activityFeed: false,
      scoreboard: false,
      showOrgPanel: false,
      showStateBoard: false,
      layoutPicker: false,
    });
    expect(data.layout).toMatchObject({
      theme: "free",
      preset: "fit",
      spec: { aspect: 2.4 },
      presets: [],
      agent: null,
      request: null,
    });
    expect(officeDataOf([host()]).layout).toBeUndefined();
  });
  it("fills the complete upstream agent contract", () => {
    const agent = officeAgentOf(employee, "Team", "Local host", "lead", 200);
    expect(Object.keys(agent).sort()).toEqual(
      [
        "id",
        "name",
        "role",
        "title",
        "reportsTo",
        "managerId",
        "department",
        "isChief",
        "state",
        "needsApproval",
        "stuck",
        "stuckReason",
        "since",
        "issue",
        "runId",
        "thought",
        "justFinished",
        "progress",
        "queueDepth",
        "oldestWaitMinutes",
        "level",
        "levelName",
        "reportsCount",
        "costCents",
        "costTodayCents",
        "tokens",
        "tokensToday",
        "overBudget",
      ].sort(),
    );
    expect(agent).toMatchObject({
      costCents: 125,
      tokens: 42,
      managerId: "lead",
      since: new Date(100_000).toISOString(),
    });
    expect(agentDetailOf(agent, [agent]).office).toBe(agent);
  });

  it.each<[OfficePose, string, boolean, boolean]>([
    ["typing", "working", false, false],
    ["reading", "thinking", false, false],
    ["waiting", "blocked", false, false],
    ["done", "idle", false, true],
    ["idle", "idle", false, false],
    ["asleep", "idle", false, false],
  ])("maps %s", (pose, state, needsApproval, justFinished) => {
    expect(officeAgentOf({ ...employee, pose }, "Team", "Host", "lead", 200)).toMatchObject({
      state,
      needsApproval,
      justFinished,
    });
  });

  it("groups by host with one CTO chief and host-qualified ids", () => {
    const data = officeDataOf([host(), host("remote", "Remote")], [], 200_000);
    expect(new Set(data.agents.map((agent) => agent.department))).toEqual(new Set(["CTO", "Local host", "Remote"]));
    expect(data.agents.filter((agent) => agent.isChief).map((agent) => agent.id)).toEqual([CTO_ID]);
    expect(data.agents.find((agent) => agent.id === "remote::lead")).toMatchObject({
      managerId: CTO_ID,
      issue: { id: "remote::card" },
    });
    expect(data.settings.theme).toBe("free");
    expect(data).not.toHaveProperty("layout");
  });

  it("emits no baseline handoffs and preserves event timestamps", () => {
    const agent = officeAgentOf(employee, "Team", "Host", "lead", 200);
    expect(handoffsOf([agent], null, [], "first")).toEqual([]);
    const history = handoffsOf([agent], new Set(["lead"]), [], "second");
    expect(history).toEqual([{ from: "lead", to: "worker", issue: "Team", at: "second" }]);
    expect(handoffsOf([agent], new Set(["lead", "worker"]), history, "third")).toEqual(history);
  });

  it("maps waiting entries to resolvable host-qualified decisions", () => {
    const source = host("remote", "Remote");
    source.state!.waiting = [{ key: "ask", id: "lead", card: "card", name: "Lead", updated: 100, snippet: "Proceed?" }];
    source.state!.session_panes = { lead: "%1" };
    const [entry] = decisionsOf([source]);
    expect(decisionItemOf(entry)).toMatchObject({
      id: "remote::ask@100",
      targetId: "remote::ask",
      kind: "request_confirmation",
      resolvable: true,
      link: "/issues/remote::card",
    });
    expect(decisionItemOf({ ...entry, pane: null }).resolvable).toBe(false);
  });
});
