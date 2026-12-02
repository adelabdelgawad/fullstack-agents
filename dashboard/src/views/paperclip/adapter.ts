import type { OfficeAgent, OfficeData, Handoff, OfficeState } from "../../../vendor/paperclip-office/src/shared/office";
import type { DecisionItem } from "../../../vendor/paperclip-office/src/shared/decisions";
import type { AgentDetail } from "../../../vendor/paperclip-office/src/worker/agent-detail";
import { DEFAULTS } from "../../../vendor/paperclip-office/src/shared/settings";
import { DEFAULT_SPEC } from "../../../vendor/paperclip-office/src/layout/spec";
import {
  CTO_ID,
  hostKey,
  officeOfHosts,
  stuckOf,
  STUCK_S,
  type OfficeEmployee,
  type OfficeHost,
  type OfficePose,
} from "../office/model";
import { questionOf, QUICK_ANSWERS, sendAnswer, type Decision } from "../office/decisions";

const poses: Record<OfficePose, OfficeState> = {
  typing: "working",
  reading: "thinking",
  waiting: "blocked",
  done: "idle",
  idle: "idle",
  asleep: "idle",
};

export function officeAgentOf(
  employee: OfficeEmployee,
  label: string,
  department: string,
  manager: string | null,
  now: number,
): OfficeAgent {
  const reason = stuckOf(employee, now);
  return {
    id: employee.id,
    name: employee.person || employee.name,
    role: employee.role,
    title: label,
    reportsTo: manager,
    managerId: manager,
    department,
    isChief: employee.id === CTO_ID,
    state: poses[employee.pose],
    needsApproval: false,
    stuck: Boolean(reason),
    stuckReason: reason,
    since: employee.since ? new Date(employee.since * 1000).toISOString() : null,
    issue: employee.cardKey
      ? {
          id: hostKey(employee.host || "", employee.cardKey),
          label,
          title: employee.bubble,
          status: employee.pose === "done" ? "done" : employee.pose === "waiting" ? "blocked" : "in_progress",
        }
      : null,
    runId: null,
    thought: employee.bubble || null,
    justFinished: employee.pose === "done",
    progress: employee.progress?.total ? employee.progress.done / employee.progress.total : null,
    queueDepth: 0,
    oldestWaitMinutes: null,
    level: 0,
    levelName: "Member",
    reportsCount: employee.reports?.length || 0,
    costCents: Math.round((employee.cost || 0) * 100),
    costTodayCents: 0,
    tokens: employee.tokens,
    tokensToday: 0,
    overBudget: false,
  };
}

export function officeDataOf(
  hosts: OfficeHost[],
  handoffs: Handoff[] = [],
  now = Date.now(),
  aspect?: number,
): OfficeData {
  const office = officeOfHosts(hosts);
  const agents = office.teams.flatMap((team) =>
    team.employees.map((employee) => {
      const chief = employee.id === CTO_ID;
      const manager = chief ? null : employee.role === "lead" ? CTO_ID : team.employees[0]?.id || CTO_ID;
      const department = chief ? "CTO" : hosts.find((host) => host.id === (team.host || ""))?.label || "Local host";
      return officeAgentOf(employee, team.label, department, manager, now / 1000);
    }),
  );
  return {
    generatedAt: new Date(now).toISOString(),
    stuckMinutes: STUCK_S / 60,
    agents,
    tasks: [],
    handoffs,
    approvals: [],
    budgetIncidents: [],
    settings: {
      ...DEFAULTS,
      theme: "free",
      idleRoaming: "off",
      activityFeed: false,
      scoreboard: false,
      showOrgPanel: false,
      showStateBoard: false,
      layoutPicker: false,
    },
    ...(aspect === undefined
      ? {}
      : {
          layout: {
            theme: "free" as const,
            preset: "fit",
            spec: { ...DEFAULT_SPEC, aspect },
            presets: [],
            agent: null,
            request: null,
          },
        }),
  };
}

/** Keep a baseline and immutable event timestamps across state snapshots. */
export function handoffsOf(
  agents: OfficeAgent[],
  previous: Set<string> | null,
  history: Handoff[],
  at: string,
): Handoff[] {
  if (!previous) return [];
  const added = agents.filter(
    (agent) => !previous.has(agent.id) && agent.managerId && agent.role !== "lead" && !agent.isChief,
  );
  return [
    ...history,
    ...added.map((agent) => ({ from: agent.managerId!, to: agent.id, issue: agent.issue?.label || agent.name, at })),
  ];
}

export function decisionsOf(hosts: OfficeHost[]): Decision[] {
  return hosts.flatMap((host) =>
    (host.state?.waiting || []).map((entry) => ({
      ...entry,
      host: host.id,
      pane: typeof entry.id === "string" ? host.state?.session_panes?.[entry.id] : null,
    })),
  );
}

export function decisionItemOf(entry: Decision): DecisionItem {
  const targetId = hostKey(entry.host, entry.key);
  const question = questionOf(entry);
  return {
    id: `${targetId}@${entry.updated}`,
    targetId,
    kind: "request_confirmation",
    issueId: hostKey(entry.host, entry.card),
    issueLabel: entry.card,
    issueTitle: entry.name,
    title: entry.name,
    summary: question,
    details: question,
    requester: entry.name,
    createdAt: new Date(entry.updated * 1000).toISOString(),
    resolvable: Boolean(entry.pane),
    link: `/issues/${hostKey(entry.host, entry.card)}`,
    acceptLabel: QUICK_ANSWERS[0],
    rejectLabel: QUICK_ANSWERS[1],
    allowReason: false,
    requesterRole: null,
    issueStatus: "blocked",
    issuePriority: null,
    assignee: null,
    facts: [],
  };
}

export async function respondDecision(entries: Decision[], params: Record<string, unknown>): Promise<void> {
  const entry = entries.find((item) => hostKey(item.host, item.key) === params.interactionId);
  if (!entry?.pane) throw new Error("This decision has no active pane");
  if (params.action !== "accept" && params.action !== "reject") throw new Error("Unknown decision action");
  await sendAnswer(entry, QUICK_ANSWERS[params.action === "accept" ? 0 : 1]);
}

export function agentDetailOf(agent: OfficeAgent, agents: OfficeAgent[]): AgentDetail {
  const manager = agents.find((item) => item.id === agent.managerId);
  const issue = agent.issue && {
    id: agent.issue.id,
    identifier: agent.issue.label,
    title: agent.issue.title,
    status: agent.issue.status,
  };
  return {
    agent: { id: agent.id, name: agent.name, role: agent.role, title: agent.title, status: agent.state, icon: null },
    office: agent,
    manager: manager ? { id: manager.id, name: manager.name } : null,
    reports: agents.filter((item) => item.managerId === agent.id).map(({ id, name }) => ({ id, name })),
    openIssues: issue && issue.status !== "done" ? [issue] : [],
    doneIssues: issue?.status === "done" ? [issue] : [],
    runs: [],
    cost: "auto",
  };
}
