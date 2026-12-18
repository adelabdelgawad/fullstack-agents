import type { Card } from "../../../lib/types";
import { isRunning, needsHuman } from "../../../lib/cards";

// FSA has already filtered and ranked these cards in AgentsView.
// It has one node in scope and no remote message matches.
export const nameOf = (card: Card) => card.title || card.label || card.sessions[0]?.name || card.key;
export const projectOf = (card: Card) => card.repo?.split("/").filter(Boolean).at(-1) ?? "";
export const branchOf = (card: Card) => card.tree?.branch || card.sessions[0]?.branch || card.worktree;

export function buildThreadActionItems(input: { threads: readonly Card[]; runThread: (thread: Card) => void }) {
  // Callers order these: recents by last use, search results by rank.
  const visibleThreads = input.threads;
  return visibleThreads.map((thread) => {
    return Object.assign(
      {
        id: thread.key,
        key: thread.key,
        title: nameOf(thread),
        project: projectOf(thread),
        branch: branchOf(thread),
        worktreePath: thread.worktree,
        updated: thread.updated,
        updatedAt: new Date(thread.updated * 1000).toISOString(),
        running: isRunning(thread),
        waiting: needsHuman(thread),
        done: thread.phase === "complete" && !isRunning(thread),
      },
      {
        run: async () => {
          await input.runThread(thread);
        },
      },
    );
  });
}
