"use client";

import { useLanguage } from "@/hooks/use-language";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { createConversation } from "@/app/(app)/chat/actions";
import {
  ArtifactPanelView,
  ArtifactProvider,
  useArtifactState,
  type ArtifactPanel,
} from "@/components/chat/artifact-panel";
import { useAttachmentChips, type Chip } from "@/components/chat/attachment-chip";
import { useConversations, useTurns } from "@/components/chat/chat-provider";
import { Composer } from "@/components/chat/composer";
import { StarterButtons } from "@/components/chat/starter-buttons";
import { IncognitoGreeting, IncognitoNote, IncognitoToggle } from "@/components/chat/incognito";
import { MessageList } from "@/components/chat/message-list";
import { ModelPicker, useModelChoice } from "@/components/chat/model-picker";
import { branchTip } from "@/lib/chat/branches";
import { htmlTitle, lastHtmlBlock } from "@/lib/chat/html";
import { effortFor } from "@/lib/chat/models";
import type { LiveTurn } from "@/lib/chat/turns";
import type { ConversationDto, FeedbackDto, MessageDto } from "@/lib/types/api";

const NEAR_BOTTOM_PX = 80;

function ErrorNote({ message }: { message: string | null }) {
  return (
    <div role="alert" className="min-h-0">
      {message ? <p className="px-1 pb-2 text-ui text-danger">{message}</p> : null}
    </div>
  );
}

function useComposerState(
  conversation: ConversationDto | null,
  initialMessages: MessageDto[],
  incognito: boolean,
  projectId?: string,
) {
  const router = useRouter();
  const files = useAttachmentChips();
  const { models, defaultModel, skills, connectors, upsertConversation } = useConversations();
  const [skill, setSkill] = useState<string | null>(null);
  const [knowledge, setKnowledge] = useState(false);
  const { turnsFor, send, stop, webSearch, setWebSearch } = useTurns();
  const { model, setModel, effort, setEffort } = useModelChoice(
    models,
    conversation?.model ?? null,
    defaultModel,
  );
  const turnEffort = () =>
    effortFor(
      models.find((m) => m.id === model),
      effort,
    );
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<ConversationDto | null>(null);
  const turns = conversation ? turnsFor(conversation.id) : [];
  const streaming = turns.some((t) => t.status === "pending" || t.status === "streaming");

  const hadFiles =
    initialMessages.some((m) => m.attachments.length > 0) || turns.some((t) => t.attachments.length > 0);

  const restore = (content: string, ready: Chip[], message: string, used: string | null) => {
    setText(content);
    setSkill(used);
    files.restore(ready);
    setError(message);
  };

  const submitThread = async (
    target: ConversationDto,
    content: string,
    ready: Chip[],
    used: string | null,
  ) => {
    const override = model !== target.model ? model : undefined;
    const attachments = ready.flatMap((chip) => (chip.attachment ? [chip.attachment] : []));
    const result = await send(
      target.id,
      content,
      override,
      attachments,
      hadFiles || ready.length > 0,
      { effort: turnEffort(), skill: used ?? undefined, parentId: branchTip(initialMessages, turns), knowledge, webSearch },
    );
    if (!result.started) restore(content, ready, result.message, used);
  };

  const submitHome = async (content: string, ready: Chip[], used: string | null) => {
    let target = created;
    if (!target) {
      const result = await createConversation(model, { incognito, projectId });
      if (!result.ok) {
        restore(content, ready, result.message, used);
        return;
      }
      target = result.conversation;
      setCreated(target);
      upsertConversation(target);
    }
    const attachments = ready.flatMap((chip) => (chip.attachment ? [chip.attachment] : []));
    const result = await send(
      target.id,
      content,
      undefined,
      attachments,
      ready.length > 0,
      { effort: turnEffort(), skill: used ?? undefined, parentId: null, knowledge, webSearch },
    );
    if (result.started) router.push(`/chat/${target.id}`);
    else restore(content, ready, result.message, used);
  };

  const canSend = (text.trim() !== "" || files.readyCount > 0) && !files.uploading;

  const submit = async () => {
    if (!canSend || creating || streaming) return;
    const content = text.trim();
    const ready = files.takeReady();
    const used = skill;
    setError(null);
    setText("");
    setSkill(null);
    if (conversation) {
      await submitThread(conversation, content, ready, used);
      return;
    }
    setCreating(true);
    try {
      await submitHome(content, ready, used);
    } finally {
      setCreating(false);
    }
  };

  return {
    incognitoLocked: creating || created !== null,
    files,
    canSend,
    models,
    skills,
    connectors,
    skill,
    setSkill,
    knowledge,
    setKnowledge,
    webSearch,
    setWebSearch,
    model,
    setModel,
    effort,
    setEffort,
    text,
    setText,
    error,
    turns,
    streaming,
    submit: () => void submit(),
    stop: () => conversation && stop(conversation.id),
  };
}

function useAutoOpen(turns: LiveTurn[], panel: ArtifactPanel) {
  const { t } = useLanguage();
  const live = useRef(new Set<string>());
  const { open } = panel;
  useEffect(() => {
    for (const turn of turns) {
      if (turn.status === "pending" || turn.status === "streaming") live.current.add(turn.key);
      else if (live.current.delete(turn.key) && turn.status === "done") {
        const html = lastHtmlBlock(turn.assistantText);
        if (html !== null) open(html, htmlTitle(html, t.chat.html), null, turn.assistantMessageId);
      }
    }
  }, [turns, open, t.chat.html]);
}

export function ChatView({
  conversation,
  initialMessages,
  greeting,
  summarizedThrough = null,
  turnRunning = false,
  initialFeedback = [],
  projectId,
  starters = [],
}: {
  conversation: ConversationDto | null;
  initialMessages: MessageDto[];
  initialFeedback?: FeedbackDto[];
  greeting?: React.ReactNode;
  summarizedThrough?: string | null;
  turnRunning?: boolean;
  projectId?: string;
  starters?: string[];
}) {
  const [incognito, setIncognito] = useState(false);
  const { resume, turnsFor } = useTurns();
  const resumeAttempted = useRef(false);
  useEffect(() => {
    if (resumeAttempted.current || !turnRunning || !conversation) return;
    resumeAttempted.current = true;
    if (!turnsFor(conversation.id).some((turn) => turn.status === "pending" || turn.status === "streaming")) {
      void resume(conversation.id);
    }
  }, [conversation, resume, turnRunning, turnsFor]);
  const state = useComposerState(conversation, initialMessages, incognito, projectId);
  const scroller = useRef<HTMLDivElement>(null);
  const projectComposer = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  const { turns } = state;
  const panel = useArtifactState();
  useAutoOpen(turns, panel);

  useEffect(() => {
    const element = scroller.current;
    if (element && nearBottom.current) element.scrollTop = 0;
  }, [turns, initialMessages]);

  const composer = (
    <>
      <ErrorNote message={state.error ?? state.files.notice} />
      <Composer
        value={state.text}
        onChange={state.setText}
        onSubmit={() => {
          nearBottom.current = true;
          state.submit();
        }}
        onStop={state.stop}
        streaming={state.streaming}
        disabled={state.models.length === 0}
        chips={state.files.chips}
        canSend={state.canSend}
        onFiles={state.files.add}
        onRemoveChip={state.files.remove}
        skills={state.skills}
        connectors={state.connectors}
        skill={state.skill}
        onSkill={state.setSkill}
        knowledge={state.knowledge}
        onKnowledge={state.setKnowledge}
        webSearch={state.webSearch}
        onWebSearch={state.setWebSearch}
        autoFocus={conversation === null}
        picker={
          <ModelPicker
            models={state.models}
            value={state.model}
            onChange={state.setModel}
            effort={state.effort}
            onEffortChange={state.setEffort}
          />
        }
      />
    </>
  );

  if (!conversation && projectId) return <div ref={projectComposer} className="w-full">
    {composer}
    {state.text === "" && starters.length > 0 ? <StarterButtons starters={starters} onSelect={(starter) => {
      state.setText(starter);
      projectComposer.current?.querySelector<HTMLElement>('[role="textbox"]')?.focus();
    }} /> : null}
  </div>;

  if (!conversation) {
    return (
      <div className="relative flex h-full flex-col items-center justify-center gap-8 px-4 py-10 md:px-8">
        <IncognitoToggle on={incognito} onChange={setIncognito} disabled={state.incognitoLocked} />
        {incognito ? <IncognitoGreeting /> : greeting}
        <div className="w-full max-w-chat">{composer}</div>
      </div>
    );
  }

  return (
    <ArtifactProvider value={panel}>
      <div className="flex h-full">
        <div className="flex h-full min-w-0 flex-1 flex-col">
          <div
            ref={scroller}
            onScroll={(event) => {
              const el = event.currentTarget;
              nearBottom.current = -el.scrollTop <= NEAR_BOTTOM_PX;
            }}
            // Reversed so the server-rendered page paints at the bottom: scrollTop 0 is the bottom, negative is up.
            className="relative flex flex-1 flex-col-reverse overflow-y-auto"
          >
            <div className="mx-auto mb-auto w-full max-w-chat shrink-0 px-4 py-8 md:px-8">
              <MessageList
                conversationId={conversation.id}
                messages={initialMessages}
                initialFeedback={initialFeedback}
                turns={state.turns}
                summarizedThrough={summarizedThrough}
              />
            </div>
          </div>
          <div className="mx-auto w-full max-w-chat px-4 pb-4 md:px-8">
            {conversation.incognito ? <IncognitoNote /> : null}
            {composer}
          </div>
        </div>
        <ArtifactPanelView panel={panel} shareable={!conversation.incognito} />
      </div>
    </ArtifactProvider>
  );
}
