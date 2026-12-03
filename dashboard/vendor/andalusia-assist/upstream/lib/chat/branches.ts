import type { MessageDto } from "../types/api";
import type { LiveTurn } from "./turns";

export interface SiblingPosition {
  /** 1-based position among the siblings; 1 when the message has no recorded siblings. */
  index: number;
  count: number;
  previous?: string;
  next?: string;
}

/** The path messages up to and including `id`; null keeps none, an unknown id keeps all. */
export function cutAt(messages: readonly MessageDto[], id: string | null): MessageDto[] {
  if (id === null) return [];
  const index = messages.findIndex((message) => message.id === id);
  return index === -1 ? [...messages] : messages.slice(0, index + 1);
}

export function siblingPosition(message: MessageDto): SiblingPosition {
  const ids = message.siblingIds;
  const at = ids.indexOf(message.id);
  if (at === -1) return { index: 1, count: Math.max(ids.length, 1) };
  return { index: at + 1, count: ids.length, previous: ids[at - 1], next: ids[at + 1] };
}

/** A turn hangs under `parentId` until the server copy of the path holds its reply. */
function isOpen(turn: LiveTurn, known: ReadonlySet<string>): boolean {
  if (turn.parentId === undefined) return false;
  return turn.assistantMessageId === undefined || !known.has(turn.assistantMessageId);
}

/** The shown path: while an edit or retry is open, the old tail is hidden at once. */
export function branchView(
  messages: readonly MessageDto[],
  allTurns: readonly LiveTurn[],
): { messages: MessageDto[]; turns: LiveTurn[] } {
  const known = new Set(messages.map((message) => message.id));
  // Turns before the newest one stored on the path are on it already or on a replaced branch.
  const settled = allTurns.findLastIndex(
    (turn) => turn.assistantMessageId !== undefined && known.has(turn.assistantMessageId),
  );
  const turns = allTurns.slice(settled + 1);
  const anchor = turns.findLastIndex(
    (turn) => isOpen(turn, known) && (turn.parentId === null || known.has(turn.parentId ?? "")),
  );
  const open = turns[anchor];
  if (open?.parentId === undefined) return { messages: [...messages], turns: [...turns] };
  return { messages: cutAt(messages, open.parentId), turns: turns.slice(anchor) };
}

/** Id of the last message of the branch shown: the newest live turn's stored id, else the path's last. */
export function branchTip(messages: readonly MessageDto[], turns: readonly LiveTurn[]): string | null {
  for (let i = turns.length - 1; i >= 0; i--) {
    const turn = turns[i];
    const id = turn?.assistantMessageId ?? turn?.userMessageId;
    if (id !== undefined) return id;
  }
  return messages.at(-1)?.id ?? null;
}
