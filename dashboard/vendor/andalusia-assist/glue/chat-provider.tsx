import { createContext, useContext, useState, type ReactNode } from "react";
import type { ApprovalDecision, AttachmentDto, ConversationDto, GroupDto, ModelDto, ProjectDto, SkillDto, UserConnectorDto } from "../upstream/lib/types/api";
import type { LiveTurn } from "../upstream/lib/chat/turns";
import type { AnswerResult } from "../upstream/lib/chat/stream";
import { unavailable } from "./actions-chat";

export type { LiveTurn } from "../upstream/lib/chat/turns";
export type SendResult = { started: true } | { started: false; message: string };
export interface AssistSession {
  conversation: ConversationDto;
  host: string;
  cardKey: string;
  sid: string;
  workerId?: string;
  run?: boolean;
  pane?: string;
}
interface SendOptions { webSearch?: boolean; effort?: string; skill?: string; parentId?: string | null; knowledge?: boolean }
interface ConversationsValue {
  conversations: ConversationDto[]; groups: GroupDto[]; projects: ProjectDto[];
  models: ModelDto[]; defaultModel: string | null; skills: SkillDto[]; connectors: UserConnectorDto[];
  upsertConversation: (conversation: ConversationDto) => void;
  patchConversation: (conversation: ConversationDto) => void;
  removeConversation: (id: string) => void;
  upsertGroup: (group: GroupDto) => void;
  removeGroup: (id: string) => void;
  upsertProject: (project: ProjectDto) => void;
  removeProject: (id: string) => void;
  clearConversations: () => void;
}
interface TurnsValue {
  resume: (id: string) => Promise<SendResult>;
  webSearch: boolean; setWebSearch: (on: boolean) => void;
  turnsFor: (id: string) => LiveTurn[];
  send: (id: string, content: string, model?: string, attachments?: AttachmentDto[], refreshFiles?: boolean, options?: SendOptions) => Promise<SendResult>;
  retry: (id: string, userMessageId: string, model?: string, knowledge?: boolean, webSearch?: boolean) => Promise<SendResult>;
  resetTurns: (id: string) => void;
  stop: (id: string) => void;
  answerApproval: (id: string, decision: ApprovalDecision) => Promise<AnswerResult>;
}
const Context = createContext<(ConversationsValue & TurnsValue & { selected: string; select: (id: string) => void }) | null>(null);
const models: ModelDto[] = [{ id: "session", name: "Session", description: "The session's configured model", tier: "primary", efforts: [], isDefault: true }];
const noTurns: LiveTurn[] = [];
const noMutation = unavailable;
const noSend = async (): Promise<SendResult> => ({ started: false, message: unavailable().message });

export async function sendToSession(
  session: AssistSession | undefined, text: string, focusNode: (host: string) => void,
  post: (url: string, body: { pane: string; kind: "prompt"; text: string }) => Promise<{ ok?: boolean; error?: string } | undefined>,
): Promise<SendResult> {
  if (!session?.pane) return { started: false, message: "This session has no terminal pane to send to" };
  focusNode(session.host);
  try {
    const result = await post("/api/herdr/send", { pane: session.pane, kind: "prompt", text });
    return result?.ok ? { started: true } : { started: false, message: result?.error || "Could not send" };
  } catch (error) {
    return { started: false, message: error instanceof Error ? error.message : "Could not send" };
  }
}

export function AssistDataProvider({ sessions, groups, selected, select, focusNode, post, children }: {
  sessions: AssistSession[]; groups: GroupDto[]; selected: string; select: (id: string) => void;
  focusNode: (host: string) => void; post: Parameters<typeof sendToSession>[3]; children: ReactNode;
}) {
  const [webSearch, setWebSearch] = useState(false);
  return <Context.Provider value={{
    conversations: sessions.map((session) => session.conversation), groups, projects: [], models,
    defaultModel: "session", skills: [], connectors: [], selected, select,
    upsertConversation: noMutation, patchConversation: noMutation, removeConversation: noMutation,
    upsertGroup: noMutation, removeGroup: noMutation, upsertProject: noMutation, removeProject: noMutation, clearConversations: noMutation,
    webSearch, setWebSearch, turnsFor: () => noTurns,
    send: (id, text, _model, attachments) => attachments?.length ? noSend() : sendToSession(sessions.find((s) => s.conversation.id === id), text, focusNode, post),
    resume: noSend, retry: noSend, resetTurns: noMutation, stop: noMutation, answerApproval: async () => "failed",
  }}>{children}</Context.Provider>;
}
export function useAssistSelection() {
  const value = useContext(Context);
  if (!value) throw new Error("AssistDataProvider is required");
  return value;
}
export function useConversations(): ConversationsValue { return useAssistSelection(); }
export function useTurns(): TurnsValue { return useAssistSelection(); }
