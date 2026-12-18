import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../../state/atoms";
import { isAdmin } from "../../account";
import { useEffect, useState } from "react";
import { ReplyExtras } from "../../../vendor/andalusia-assist/glue/message-actions";
import { ReplyActions } from "./ReplyActions";
import { ChatView } from "../../../vendor/andalusia-assist/upstream/components/chat/chat-view";
import { Sidebar } from "../../../vendor/andalusia-assist/upstream/components/sidebar/sidebar";
import { LanguageProvider } from "../../../vendor/andalusia-assist/upstream/hooks/use-language";
import { AssistDataProvider, type AssistSession } from "../../../vendor/andalusia-assist/glue/chat-provider";
import type { ConversationDto, MessageDto, UserDto } from "../../../vendor/andalusia-assist/upstream/lib/types/api";
import { focusNode } from "../../state";
import { postJson } from "../../lib/api";
import { needsHuman } from "../../lib/cards";
import { useConversation, useSessionGroups, workersOf } from "./ChatConsole";
import { isCtoCard } from "./model";
import "../../../vendor/andalusia-assist/glue/assist.css";

const epoch = new Date(0).toISOString();
const user: UserDto = {
  id: "dashboard",
  username: "dashboard",
  email: null,
  title: null,
  displayName: "Dashboard",
  role: "user",
  status: "active",
  createdAt: epoch,
  lastLoginAt: null,
};

export function sessionsToAssist(
  groups: ReturnType<typeof useSessionGroups>,
  panesFor: (host: string) => Record<string, string>,
): AssistSession[] {
  return groups.flatMap((group) =>
    group.cards.flatMap((card) => {
      const sid = card.sessions[0]?.id || "";
      const at = new Date(card.updated * 1000).toISOString();
      const pinned = needsHuman(card);
      const conversation: ConversationDto = {
        id: `${group.id}::${card.key}`,
        title: card.sessions[0]?.name || card.title || card.label || card.key,
        incognito: false,
        model: "session",
        createdAt: at,
        updatedAt: at,
        groupId: groups.length > 1 ? group.id || "local" : null,
        projectId: null,
        pinned,
        pinnedAt: pinned ? at : null,
      };
      const lead: AssistSession = {
        conversation,
        host: group.id,
        cardKey: card.key,
        sid,
        pane: panesFor(group.id)[sid],
      };
      return [
        lead,
        ...workersOf(card)
          .filter((worker) => !worker.shell)
          .map((worker) => ({
            ...lead,
            sid: worker.sid || sid,
            workerId: worker.id,
            run: worker.run,
            pane: panesFor(group.id)[worker.sid || sid],
            conversation: { ...conversation, id: `${conversation.id}::${worker.id}`, title: worker.label },
          })),
      ];
    }),
  );
}

export function messagesToAssist(messages: ReturnType<typeof useConversation>, id: string): MessageDto[] {
  return messages
    .filter((message) => message.role !== "tool")
    .map((message, index) => ({
      id: `${id}:${index}`,
      role: message.role as "user" | "assistant",
      content: message.text,
      model: message.role === "assistant" ? "session" : null,
      createdAt: new Date(message.at * 1000).toISOString(),
      attachments: [],
      parentId: index ? `${id}:${index - 1}` : null,
      siblingIds: [],
      sources: [],
    }));
}

/** The card of the host's CTO session (named `cto`), for its Console tab. */
export function ctoCard<T extends { sessions: { name?: string }[] }>(cards: T[] | undefined): T | undefined {
  return cards?.find(isCtoCard);
}

/** The host's CTO session (`fsa-cto start`, named `cto`): the CTO chat talks to it unless another session is picked. */
export function ctoSession(sessions: AssistSession[]): AssistSession | undefined {
  return sessions.find((session) => !session.workerId && session.conversation.title === "cto");
}

export function StartCto() {
  const [status, setStatus] = useState("");
  if (!isAdmin()) return <p>No CTO session available</p>;
  const start = async () => {
    setStatus("Starting…");
    try {
      const reply = await postJson<{ ok: boolean; state: string; error: string }>("/api/cto/start", {});
      setStatus(
        reply?.ok
          ? reply.state === "running"
            ? "The CTO session is running"
            : "CTO started in herdr tab cto"
          : reply?.error || "Could not start the CTO",
      );
    } catch (error) {
      setStatus(`Could not start the CTO (${String(error)})`);
    }
  };
  return (
    <div className="assist-start-cto">
      <p>No CTO session is running on this host.</p>
      <button type="button" onClick={() => void start()} disabled={status === "Starting…"}>
        Start CTO
      </button>
      {status && <p role="status">{status}</p>}
    </div>
  );
}

function Conversation({ session }: { session: AssistSession }) {
  const messages = useConversation(session.sid || undefined, session.workerId, session.run);
  const replies = messages.filter((message) => message.role !== "tool");
  const initial = messagesToAssist(messages, session.conversation.id);
  const files = new Map(initial.map((message, index) => [message.id, replies[index].filesUrl]));
  return (
    <ReplyExtras.Provider value={(id) => <ReplyActions key={files.get(id)} url={files.get(id)} />}>
      <ChatView conversation={session.conversation} initialMessages={initial} />
    </ReplyExtras.Provider>
  );
}

export function AssistChat({
  mode,
  host = "",
  cardKey,
  workerId,
}: {
  mode: "cto" | "lead" | "worker";
  host?: string;
  cardKey?: string;
  workerId?: string;
}) {
  const groups = useSessionGroups();
  const node = useAtomValue(atoms.node);
  const state = useAtomValue(atoms.state);
  const nodeStates = useAtomValue(atoms.nodeStates);
  const sessions = sessionsToAssist(groups, (id) => (id === node ? state : nodeStates[id]?.state)?.session_panes || {});
  const [picked, setPicked] = useState("");
  const wanted = mode === "cto" ? picked : `${host}::${cardKey}${workerId ? `::${workerId}` : ""}`;
  const selected =
    sessions.find((session) => session.conversation.id === wanted) ||
    (mode === "cto" ? ctoSession(sessions) : undefined);
  useEffect(() => {
    if (selected) focusNode(selected.host);
  }, [selected?.host]);
  const select = (id: string) => {
    const session = sessions.find((item) => item.conversation.id === id);
    if (!session) return;
    focusNode(session.host);
    setPicked(id);
  };
  return (
    <div className="assist-chat" dir="ltr">
      <LanguageProvider language="en">
        <AssistDataProvider
          sessions={sessions}
          groups={
            groups.length > 1
              ? groups.map((group) => ({ id: group.id || "local", name: group.label, createdAt: epoch }))
              : []
          }
          selected={selected?.conversation.id || ""}
          select={select}
          focusNode={focusNode}
          post={postJson}
        >
          {mode === "cto" && <Sidebar user={user} />}
          <div className="assist-conversation">
            {selected && selected.host === node ? (
              <Conversation key={selected.conversation.id} session={selected} />
            ) : selected ? (
              <p>Loading session…</p>
            ) : mode === "cto" ? (
              <StartCto />
            ) : (
              <p>No session available</p>
            )}
          </div>
        </AssistDataProvider>
      </LanguageProvider>
    </div>
  );
}
