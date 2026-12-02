import type { WaitingEntry } from "../../lib/types";
import { nodeUrl, postJson } from "../../lib/api";

/** Send an answer to the waiting session on its own host. */
export async function sendAnswer(entry: Decision, answer: string): Promise<void> {
  const result = await postJson<{ ok?: boolean; error?: string }>(nodeUrl("/api/herdr/send", entry.host), {
    pane: entry.pane,
    kind: "prompt",
    text: answer,
  });
  if (!result?.ok) throw new Error(result?.error || "not sent");
}

/** A waiting entry with the host it lives on and, when herdr runs it, the pane a quick answer goes to. */
export type Decision = WaitingEntry & { host: string; pane?: string | null };

/** The answers one click (and a second to confirm) sends to a waiting session. */
export const QUICK_ANSWERS = ["Yes, go ahead", "No, stop here"] as const;

/** Oldest first: whoever has waited longest is answered first. */
export function decisionOrder(entries: Decision[]): Decision[] {
  return [...entries].sort((a, b) => (a.updated || 0) - (b.updated || 0));
}

/** How long it has waited, in the largest unit that fits: "now", "12m", "3h", "2d". */
export function ageText(updated: number, now: number): string {
  const s = Math.max(0, now - (updated || now));
  if (s < 60) return "now";
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h`;
  return `${Math.floor(s / 86400)}d`;
}

const text = (value: unknown): string => (typeof value === "string" ? value.trim() : "");

/** The whole request: what the session declared it needs, else its last question, else its last words. */
export function questionOf(entry: WaitingEntry): string {
  return text(entry.need) || text(entry.ask) || text(entry.said) || text(entry.snippet) || "Waiting for your answer";
}

/** The kind of decision, from the session's own words: an approval, a question, or a handed-back review. */
export function kindOf(entry: WaitingEntry): "Approval" | "Review" | "Question" {
  if (entry.phase === "review") return "Review";
  return /\b(approve|approval|permission|allow|proceed|go ahead|confirm)\b/i.test(questionOf(entry))
    ? "Approval"
    : "Question";
}
