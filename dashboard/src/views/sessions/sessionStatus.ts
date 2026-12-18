import { isRunning, isStale, needsHuman } from "../../lib/cards";
import type { Card, Session } from "../../lib/types";

export const filters = ["All", "Waiting on you", "Working", "Stale", "Done"] as const;
export type Filter = (typeof filters)[number];
type Blocker = { kind: string; text: string; status: string };
type Task = { id: string; title: string; status: string };

export function openWork(session: Session) {
  const tracking = session.task_tracking as { items?: Task[]; blockers?: Record<string, Blocker> } | undefined;
  const tasks = (tracking?.items ?? []).filter((t) => !["done", "skipped", "canceled", "cancelled"].includes(t.status));
  const blockers = Object.values(tracking?.blockers ?? {})
    .filter((b) => b.status === "open")
    .sort((a, b) => Number(b.kind === "user") - Number(a.kind === "user"));
  return { tasks, blockers };
}

export function sessionStatus(card: Card, session: Session, waiting: boolean) {
  const one = { ...card, sessions: [session] };
  if (waiting) return "Waiting on you";
  if (needsHuman(one)) return "Waiting";
  if (isRunning(one)) return "Working";
  if (isStale(one)) return "Stale";
  return "Done";
}

export function sessionRows(cards: Card[]) {
  return cards.flatMap((card) =>
    card.sessions.map((session) => {
      const { tasks, blockers } = openWork(session);
      const questions = blockers.filter((b) => b.kind === "user");
      const status = sessionStatus(card, session, questions.length > 0);
      const title = (card.sessions.length === 1 && card.title) || session.name || card.title || session.id;
      return { card, session, title, status, tasks, blockers, questions, project: card.repo || card.key };
    }),
  );
}

export type Row = ReturnType<typeof sessionRows>[number];

export function groups(rows: Row[], filter: Filter, query: string) {
  const result = new Map<string, Row[]>();
  for (const row of rows) {
    if (filter !== "All" && row.status !== filter) continue;
    const haystack = [
      row.title,
      row.session.name,
      row.session.id,
      row.project,
      row.session.branch,
      ...row.questions.map((q) => q.text),
    ];
    if (query && !haystack.join(" ").toLowerCase().includes(query.trim().toLowerCase())) continue;
    const group = result.get(row.project) ?? [];
    group.push(row);
    result.set(row.project, group);
  }
  return result;
}
