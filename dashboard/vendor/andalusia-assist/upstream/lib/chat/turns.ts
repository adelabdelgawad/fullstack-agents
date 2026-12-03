import { format, type Dictionary } from "../i18n/dictionary";
import type { Approval, AttachmentDto, MessageDto, ResumeEvent, SourceDto } from "../types/api";

export type TurnStatus = "pending" | "streaming" | "done" | "error" | "stopped";

export interface LiveTurn {
  key: string;
  userText: string;
  attachments: AttachmentDto[];
  generated: AttachmentDto[];
  sources?: SourceDto[];
  assistantText: string;
  model: string | null;
  /** The message this turn hangs under; null for a new first message, undefined when not tracked. */
  parentId?: string | null;
  /** The user message id when the turn is a retry: no user bubble is shown. */
  retryOf?: string;
  userMessageId?: string;
  assistantMessageId?: string;
  status: TurnStatus;
  working: boolean;
  reconnecting?: boolean;
  workLabel?: string;
  approval?: Approval;
  summarizing?: boolean;
  summarizedThrough?: string;
  startedAt?: number;
  steps?: number;
  error?: string;
}

export function withStatus(turn: LiveTurn, state: string, turns: Dictionary["chat"]["turns"], label?: string): LiveTurn {
  if (state === "summarizing") return { ...turn, summarizing: true };
  if (state === "running_code") {
    return { ...turn, working: true, workLabel: label?.trim() || turns.running, steps: (turn.steps ?? 0) + 1 };
  }
  if (state === "using_connector") {
    return { ...turn, working: true, workLabel: turns.connector, steps: (turn.steps ?? 0) + 1 };
  }
  if (state === "searching_web") {
    return { ...turn, working: true, workLabel: turns.searching, steps: (turn.steps ?? 0) + 1 };
  }
  return turn;
}

export function withApproval(turn: LiveTurn, approval: Approval): LiveTurn {
  return { ...turn, approval };
}

export function withResume(turn: LiveTurn, event: ResumeEvent, turns: Dictionary["chat"]["turns"]): LiveTurn {
  const snapshot: LiveTurn = {
    ...turn, assistantText: event.text, userMessageId: event.userMessageId,
    ...(turn.retryOf !== undefined ? { retryOf: event.userMessageId, parentId: event.userMessageId } : {}),
    sources: event.sources, summarizedThrough: event.summarizedThrough ?? undefined,
    approval: event.approval ?? undefined, startedAt: Date.now() - event.elapsedMs,
    status: "streaming", reconnecting: false, working: false, summarizing: false, workLabel: undefined,
  };
  return { ...(event.status === null ? snapshot : withStatus(snapshot, event.status, turns, event.label ?? undefined)), steps: event.steps };
}

export function waitToReconnect(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const finish = () => {
      clearTimeout(timer);
      window.removeEventListener("online", finish);
      signal.removeEventListener("abort", finish);
      resolve();
    };
    const timer = setTimeout(finish, ms);
    window.addEventListener("online", finish, { once: true });
    signal.addEventListener("abort", finish, { once: true });
    if (signal.aborted) finish();
  });
}

/** Clears the pending approval; with an id, only when it is that approval. */
export function withoutApproval(turn: LiveTurn, id?: string): LiveTurn {
  if (!turn.approval || (id !== undefined && turn.approval.id !== id)) return turn;
  return { ...turn, approval: undefined };
}

export function approvalInputText(input: unknown): string {
  if (input === undefined) return "";
  try {
    return JSON.stringify(input, null, 2) ?? "";
  } catch {
    return "";
  }
}

function hasOpenHtmlFence(text: string): boolean {
  const start = text.lastIndexOf("```html");
  return start !== -1 && !/\n\s*```/.test(text.slice(start + 7));
}

export function progressLabel(turn: LiveTurn, turns: Dictionary["chat"]["turns"]): string | null {
  if (turn.reconnecting) return turns.reconnecting;
  if (turn.summarizing) return turns.summary;
  if (turn.working) return turn.workLabel ?? turns.running;
  if (turn.assistantText === "") return turns.thinking;
  return hasOpenHtmlFence(turn.assistantText) ? turns.building : null;
}

export function elapsed(ms: number, turns: Dictionary["chat"]["turns"]): string {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  return seconds < 60 ? format(turns.seconds, { seconds }) : format(turns.minutes, { minutes: Math.floor(seconds / 60), seconds: seconds % 60 });
}

export function withDelta(turn: LiveTurn, text: string): LiveTurn {
  return { ...turn, assistantText: turn.assistantText + text, working: false, summarizing: false };
}

export function withStatusEnd(turn: LiveTurn, status: TurnStatus): LiveTurn {
  return { ...turn, status, working: false, approval: undefined, summarizing: false, reconnecting: false };
}

/** Id of the last summarized message: the newest live turn's value, else the server-seeded one. */
export function dividerAfter(initial: string | null, turns: readonly LiveTurn[]): string | null {
  for (let i = turns.length - 1; i >= 0; i--) {
    const id = turns[i]?.summarizedThrough;
    if (id !== undefined) return id;
  }
  return initial;
}

export interface VisibleTurn {
  turn: LiveTurn;
  showUser: boolean;
  showAssistant: boolean;
}

/** Ids of user messages that the server copy already follows with an assistant reply. */
function repliedUserIds(messages: readonly MessageDto[]): Set<string> {
  const ids = new Set<string>();
  messages.forEach((message, index) => {
    if (message.role === "user" && messages[index + 1]?.role === "assistant") ids.add(message.id);
  });
  return ids;
}

export function visibleTurns(
  turns: readonly LiveTurn[],
  initialMessages: readonly MessageDto[],
): VisibleTurn[] {
  const known = new Set(initialMessages.map((message) => message.id));
  const replied = repliedUserIds(initialMessages);
  const result: VisibleTurn[] = [];
  for (const turn of turns) {
    const userKnown = turn.userMessageId !== undefined && known.has(turn.userMessageId);
    const live = turn.status === "streaming" || turn.status === "pending";
    // The server copy wins only once it holds the reply (incl. stored partials); a snapshot
    // taken mid-stream has the user message but not the reply.
    if (!live && turn.userMessageId !== undefined && replied.has(turn.userMessageId)) continue;
    const assistantKnown =
      turn.assistantMessageId !== undefined && known.has(turn.assistantMessageId);
    result.push({ turn, showUser: !userKnown && turn.retryOf === undefined, showAssistant: !assistantKnown });
  }
  return result;
}
