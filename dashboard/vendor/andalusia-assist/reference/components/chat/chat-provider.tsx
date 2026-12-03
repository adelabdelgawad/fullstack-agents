"use client";

import { useLanguage } from "@/hooks/use-language";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  answerApproval as postApproval,
  streamMessage,
  streamRetry,
  streamResume,
  stopTurn,
  type AnswerResult,
  type MessageBody,
  type RetryBody,
  type StreamHandlers,
} from "@/lib/chat/stream";
import {
  withApproval,
  withResume,
  waitToReconnect,
  withDelta,
  withoutApproval,
  withStatus,
  withStatusEnd,
  type LiveTurn,
} from "@/lib/chat/turns";
import { useDailyUsage } from "@/components/usage/daily-usage";
import { localKey } from "@/lib/chat/keys";
import type {
  ApprovalDecision,
  AttachmentDto,
  ConversationDetail,
  ConversationDto,
  GroupDto,
  ModelDto,
  ProjectDto,
  SkillDto,
  UserConnectorDto,
} from "@/lib/types/api";

export type { LiveTurn } from "@/lib/chat/turns";

export type SendResult = { started: true } | { started: false; message: string };

interface ConversationsValue {
  conversations: ConversationDto[];
  groups: GroupDto[];
  projects: ProjectDto[];
  models: ModelDto[];
  defaultModel: string | null;
  skills: SkillDto[];
  connectors: UserConnectorDto[];
  upsertConversation: (conversation: ConversationDto) => void;
  patchConversation: (conversation: ConversationDto) => void;
  removeConversation: (id: string) => void;
  upsertGroup: (group: GroupDto) => void;
  removeGroup: (id: string) => void;
  upsertProject: (project: ProjectDto) => void;
  removeProject: (id: string) => void;
  clearConversations: () => void;
}

interface SendOptions {
  webSearch?: boolean;
  effort?: string;
  skill?: string;
  parentId?: string | null;
  knowledge?: boolean;
}

interface TurnsValue {
  resume: (conversationId: string) => Promise<SendResult>;
  webSearch: boolean;
  setWebSearch: (on: boolean) => void;
  turnsFor: (conversationId: string) => LiveTurn[];
  send: (
    conversationId: string,
    content: string,
    model?: string,
    attachments?: AttachmentDto[],
    refreshFiles?: boolean,
    options?: SendOptions,
  ) => Promise<SendResult>;
  retry: (
    conversationId: string,
    userMessageId: string,
    model?: string,
    knowledge?: boolean,
    webSearch?: boolean,
  ) => Promise<SendResult>;
  resetTurns: (conversationId: string) => void;
  stop: (conversationId: string) => void;
  answerApproval: (id: string, decision: ApprovalDecision) => Promise<AnswerResult>;
}

const ConversationsContext = createContext<ConversationsValue | null>(null);
const TurnsContext = createContext<TurnsValue | null>(null);

const NO_TURNS: LiveTurn[] = [];

function byUpdatedDesc(a: ConversationDto, b: ConversationDto): number {
  return Date.parse(b.updatedAt) - Date.parse(a.updatedAt);
}

async function fetchDetail(id: string): Promise<ConversationDetail | null> {
  try {
    const response = await fetch(`/backend/chat/conversations/${encodeURIComponent(id)}`, {
      headers: { accept: "application/json" },
    });
    if (!response.ok) return null;
    return (await response.json()) as ConversationDetail;
  } catch {
    return null;
  }
}

async function fetchConversation(id: string): Promise<ConversationDto | null> {
  return (await fetchDetail(id))?.conversation ?? null;
}

async function fetchGenerated(id: string, assistantMessageId: string): Promise<AttachmentDto[]> {
  const detail = await fetchDetail(id);
  const message = detail?.messages.find((item) => item.id === assistantMessageId);
  return message?.attachments ?? [];
}

export function ChatProvider({
  initialConversations,
  initialGroups,
  initialProjects,
  models,
  defaultModel,
  skills,
  connectors,
  children,
}: {
  initialConversations: ConversationDto[];
  initialGroups: GroupDto[];
  initialProjects: ProjectDto[];
  models: ModelDto[];
  defaultModel: string | null;
  skills: SkillDto[];
  connectors: UserConnectorDto[];
  children: React.ReactNode;
}) {
  const { t } = useLanguage();
  const router = useRouter();
  const [conversations, setConversations] = useState(initialConversations);
  const [groups, setGroups] = useState(initialGroups);
  const [projects, setProjects] = useState(initialProjects);
  const [turns, setTurns] = useState<Record<string, LiveTurn[]>>({});
  const [webSearch, setWebSearch] = useState(false);
  const conversationsRef = useRef(conversations);
  const controllers = useRef(new Map<string, AbortController>());

  useEffect(() => {
    conversationsRef.current = conversations;
  }, [conversations]);

  useEffect(() => {
    const active = controllers.current;
    return () => {
      for (const controller of active.values()) controller.abort();
    };
  }, []);

  const upsertConversation = useCallback((conversation: ConversationDto) => {
    if (conversation.incognito) return;
    setConversations((previous) =>
      [conversation, ...previous.filter((item) => item.id !== conversation.id)].sort(byUpdatedDesc),
    );
  }, []);

  const patchConversation = useCallback((fresh: ConversationDto) => {
    setConversations((previous) =>
      previous.map((item) =>
        item.id === fresh.id
          ? {
              ...item,
              title: fresh.title,
              groupId: fresh.groupId,
              projectId: fresh.projectId,
              pinned: fresh.pinned,
              pinnedAt: fresh.pinnedAt,
            }
          : item,
      ),
    );
  }, []);

  const removeConversation = useCallback((id: string) => {
    setConversations((previous) => previous.filter((item) => item.id !== id));
  }, []);

  const upsertGroup = useCallback((group: GroupDto) => {
    setGroups((previous) => [...previous.filter((item) => item.id !== group.id), group]);
  }, []);

  const removeGroup = useCallback((id: string) => {
    setGroups((previous) => previous.filter((item) => item.id !== id));
    setConversations((previous) =>
      previous.map((item) => (item.groupId === id ? { ...item, groupId: null } : item)),
    );
  }, []);

  const upsertProject = useCallback((project: ProjectDto) => {
    setProjects((previous) => [project, ...previous.filter((item) => item.id !== project.id)]);
  }, []);

  const removeProject = useCallback((id: string) => {
    setProjects((previous) => previous.filter((item) => item.id !== id));
    setConversations((previous) =>
      previous.map((item) => (item.projectId === id ? { ...item, projectId: null } : item)),
    );
  }, []);

  const clearConversations = useCallback(() => {
    setConversations([]);
    setTurns({});
  }, []);

  const touchConversation = useCallback((id: string) => {
    const now = new Date().toISOString();
    setConversations((previous) =>
      previous.map((item) => (item.id === id ? { ...item, updatedAt: now } : item)).sort(byUpdatedDesc),
    );
  }, []);

  const patchTurn = useCallback(
    (conversationId: string, key: string, patch: (turn: LiveTurn) => LiveTurn) => {
      setTurns((previous) => ({
        ...previous,
        [conversationId]: (previous[conversationId] ?? NO_TURNS).map((turn) =>
          turn.key === key ? patch(turn) : turn,
        ),
      }));
    },
    [],
  );

  const dropTurn = useCallback((conversationId: string, key: string) => {
    setTurns((previous) => ({
      ...previous,
      [conversationId]: (previous[conversationId] ?? NO_TURNS).filter((turn) => turn.key !== key),
    }));
  }, []);

  const refreshTitle = useCallback(
    async (id: string, superseded: () => boolean = () => false) => {
      const current = conversationsRef.current.find((item) => item.id === id);
      if (current && current.title.trim() !== "") return;
      const fresh = await fetchConversation(id);
      if (fresh && !superseded()) upsertConversation(fresh);
    },
    [upsertConversation],
  );

  const { setPercent } = useDailyUsage();

  const runTurn = useCallback(
    (
      conversationId: string,
      seed: Pick<LiveTurn, "userText" | "attachments" | "model" | "parentId" | "retryOf">,
      refreshFiles: boolean,
      open: (signal: AbortSignal, handlers: StreamHandlers) => Promise<void>,
    ): Promise<SendResult> => {
      if (controllers.current.has(conversationId)) {
        return Promise.resolve({ started: false, message: t.chat.chatProvider.progress });
      }
      const key = localKey();
      const controller = new AbortController();
      controllers.current.set(conversationId, controller);
      const turn: LiveTurn = {
        ...seed,
        key,
        generated: [],
        assistantText: "",
        status: "pending",
        working: false,
      };
      setTurns((previous) => ({
        ...previous,
        [conversationId]: [...(previous[conversationId] ?? NO_TURNS), turn],
      }));

      return new Promise<SendResult>((resolve) => {
        let started = false;
        let sawTitle = false;
        let resumed = false;
        let resumedAt = 0;
        let dropped = false;
        let fallback = false;
        const untitled =
          (conversationsRef.current.find((item) => item.id === conversationId)?.title ?? "").trim() === "";
        const fail = (message: string, status: "error" | "stopped") => {
          if (started) {
            patchTurn(conversationId, key, (item) => ({
              ...withStatusEnd(item, status),
              error: status === "error" ? message : undefined,
            }));
          } else {
            dropTurn(conversationId, key);
            resolve({ started: false, message });
          }
        };
        const handlers: StreamHandlers = {
          onResume: (event) => {
            dropped = false;
            started = true;
            resumed = true;
            resumedAt = Date.now();
            patchTurn(conversationId, key, (item) => withResume(item, event, t.chat.turns));
            resolve({ started: true });
          },
          onDropped: () => {
            dropped = true;
            patchTurn(conversationId, key, (item) => ({ ...item, reconnecting: true }));
          },
          onStart: (userMessageId) => {
            started = true;
            patchTurn(conversationId, key, (item) => ({ ...item, status: "streaming", userMessageId }));
            touchConversation(conversationId);
            void refreshTitle(conversationId, () => sawTitle);
            resolve({ started: true });
          },
          onDelta: (text) => patchTurn(conversationId, key, (item) => withDelta(item, text)),
          onSources: (sources) => patchTurn(conversationId, key, (item) => ({ ...item, sources })),
          onTitle: (title) => {
            sawTitle = true;
            setConversations((previous) =>
              previous.map((item) => (item.id === conversationId ? { ...item, title } : item)),
            );
          },
          onStatus: (state, label) => patchTurn(conversationId, key, (item) => withStatus(item, state, t.chat.turns, label)),
          onApproval: (approval) => patchTurn(conversationId, key, (item) => withApproval(item, approval)),
          onApprovalClosed: (id) => patchTurn(conversationId, key, (item) => withoutApproval(item, id)),
          onSummary: (id) => patchTurn(conversationId, key, (item) => ({ ...item, summarizedThrough: id })),
          onDone: (assistantMessageId, usagePercent) => {
            if (usagePercent !== null) setPercent(usagePercent);
            patchTurn(conversationId, key, (item) => ({
              ...withStatusEnd(item, "done"),
              assistantMessageId: assistantMessageId || undefined,
            }));
            router.refresh(); // re-seeds the shown path with the stored ids and siblingIds
            if (!resumed && untitled && !sawTitle) {
              void fetchConversation(conversationId).then((fresh) => {
                if (fresh && !sawTitle) patchConversation(fresh);
              });
            }
            if (!refreshFiles || !assistantMessageId) return;
            void fetchGenerated(conversationId, assistantMessageId).then((generated) => {
              if (generated.length > 0) {
                patchTurn(conversationId, key, (item) => ({ ...item, generated }));
              }
            });
          },
          onError: (message, code, unavailable) => {
            if (!started && unavailable) {
              fallback = true;
              return;
            }
            if (code === "daily_limit") setPercent(100);
            fail(message, "error");
          },
          onStopped: () => fail(t.chat.chatProvider.stopped, "stopped"),
        };
        const attach = async () => {
          const result = await streamResume(conversationId, controller.signal, handlers, t.chat.stream);
          if (result === "none" && !controller.signal.aborted) {
            if (fallback) fail(t.chat.stream.fallback, "error");
            else {
              dropTurn(conversationId, key);
              router.refresh();
            }
          }
          return result;
        };
        const connected = async () => {
          await open(controller.signal, handlers);
          if (controller.signal.aborted) return;
          if (fallback) {
            if (await attach() === "none") return;
            fallback = false;
          }
          let deadline = Date.now() + 120_000;
          let delay = 1000;
          let seen = resumedAt;
          while (dropped && !controller.signal.aborted) {
            if (resumedAt !== seen) {
              seen = resumedAt;
              deadline = Date.now() + 120_000;
              delay = 1000;
            }
            if (Date.now() >= deadline) break;
            await waitToReconnect(Math.min(delay, deadline - Date.now()), controller.signal);
            if (controller.signal.aborted) break;
            dropped = false;
            if (await attach() === "none") return;
            delay = Math.min(delay * 2, 15_000);
          }
          if (controller.signal.aborted) handlers.onStopped();
          else if (dropped) fail(t.chat.stream.interrupted, "error");
        };
        void connected().finally(() => {
          if (controllers.current.get(conversationId) === controller) {
            controllers.current.delete(conversationId);
          }
          if (!started) resolve({ started: false, message: t.chat.chatProvider.failed });
        });
      });
    },
    [patchTurn, dropTurn, touchConversation, refreshTitle, patchConversation, router, setPercent, t.chat.chatProvider, t.chat.turns, t.chat.stream],
  );

  const send = useCallback(
    (
      conversationId: string,
      content: string,
      model?: string,
      attachments: AttachmentDto[] = [],
      refreshFiles = false,
      { effort, skill, parentId, knowledge, webSearch }: SendOptions = {},
    ): Promise<SendResult> => {
      const body: MessageBody = { content };
      if (model) body.model = model;
      if (effort) body.effort = effort;
      if (skill) body.skill = skill;
      if (knowledge) body.knowledge = true;
      if (webSearch) body.webSearch = true;
      if (attachments.length > 0) body.attachmentIds = attachments.map((item) => item.id);
      if (parentId !== undefined) body.parentId = parentId;
      const seed = { userText: content, attachments, model: model ?? null, parentId };
      return runTurn(conversationId, seed, refreshFiles, (signal, handlers) =>
        streamMessage(conversationId, body, signal, handlers, t.chat.stream),
      );
    },
    [runTurn, t.chat.stream],
  );

  const retry = useCallback(
    (conversationId: string, userMessageId: string, model?: string, knowledge?: boolean, webSearch?: boolean): Promise<SendResult> => {
      const body: RetryBody = {};
      if (model) body.model = model;
      if (knowledge) body.knowledge = true;
      if (webSearch) body.webSearch = true;
      const seed = { userText: "", attachments: [], model: model ?? null, parentId: userMessageId, retryOf: userMessageId };
      return runTurn(conversationId, seed, false, (signal, handlers) =>
        streamRetry(conversationId, userMessageId, body, signal, handlers, t.chat.stream),
      );
    },
    [runTurn, t.chat.stream],
  );

  const resume = useCallback((conversationId: string) => runTurn(
    conversationId, { userText: "", attachments: [], model: null, retryOf: "" }, false,
    async (signal, handlers) => {
      if (await streamResume(conversationId, signal, handlers, t.chat.stream) === "none" && !signal.aborted) {
        setTurns((previous) => ({ ...previous, [conversationId]: NO_TURNS }));
        router.refresh();
      }
    },
  ), [runTurn, router, t.chat.stream]);

  const resetTurns = useCallback((conversationId: string) => {
    setTurns((previous) => ({ ...previous, [conversationId]: NO_TURNS }));
  }, []);

  const stop = useCallback((conversationId: string) => {
    void stopTurn(conversationId);
    controllers.current.get(conversationId)?.abort();
  }, []);

  const answerApproval = useCallback(async (id: string, decision: ApprovalDecision) => {
    const result = await postApproval(id, decision);
    if (result !== "failed") {
      setTurns((previous) =>
        Object.fromEntries(
          Object.entries(previous).map(([key, list]) => [key, list.map((turn) => withoutApproval(turn, id))]),
        ),
      );
    }
    return result;
  }, []);

  const conversationsValue = useMemo(
    () => ({
      conversations,
      groups,
      projects,
      models,
      defaultModel,
      skills,
      connectors,
      upsertConversation,
      patchConversation,
      removeConversation,
      upsertGroup,
      removeGroup,
      upsertProject,
      removeProject,
      clearConversations,
    }),
    [
      conversations,
      groups,
      projects,
      models,
      defaultModel,
      skills,
      connectors,
      upsertConversation,
      patchConversation,
      removeConversation,
      upsertGroup,
      removeGroup,
      upsertProject,
      removeProject,
      clearConversations,
    ],
  );
  const turnsValue = useMemo(
    () => ({
      webSearch,
      setWebSearch,
      turnsFor: (id: string) => turns[id] ?? NO_TURNS,
      send,
      retry,
      resume,
      resetTurns,
      stop,
      answerApproval,
    }),
    [webSearch, turns, send, retry, resume, resetTurns, stop, answerApproval],
  );

  return (
    <ConversationsContext value={conversationsValue}>
      <TurnsContext value={turnsValue}>{children}</TurnsContext>
    </ConversationsContext>
  );
}

export function useConversations(): ConversationsValue {
  const value = useContext(ConversationsContext);
  if (!value) throw new Error("useConversations needs ChatProvider");
  return value;
}

export function useTurns(): TurnsValue {
  const value = useContext(TurnsContext);
  if (!value) throw new Error("useTurns needs ChatProvider");
  return value;
}
