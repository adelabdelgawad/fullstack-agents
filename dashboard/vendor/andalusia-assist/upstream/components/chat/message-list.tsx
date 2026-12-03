import { useLanguage } from "@/hooks/use-language";
import { Fragment } from "react";
import { MessageIdProvider } from "@/components/chat/artifact-panel";
import { MessageAttachmentChip } from "@/components/chat/attachment-chip";
import { SourceChips } from "@/components/chat/source-chips";
import { ApprovalCard } from "@/components/chat/approval-card";
import { Markdown } from "@/components/chat/markdown";
import {
  ACTION,
  AssistantActions,
  SentUserMessage,
} from "@/components/chat/message-actions";
import { ProgressLine } from "@/components/chat/progress-line";
import { FeedbackButtons } from "@/components/chat/feedback-buttons";
import { CopyButton } from "@/components/chat/copy-button";
import { branchView } from "@/lib/chat/branches";
import type { LiveTurn } from "@/lib/chat/turns";
import { dividerAfter, visibleTurns } from "@/lib/chat/turns";
import type { AttachmentDto, FeedbackDto, MessageDto } from "@/lib/types/api";

function Chips({ items, end }: { items: AttachmentDto[]; end?: boolean }) {
  if (items.length === 0) return null;
  return (
    <div className={`flex flex-wrap gap-2 ${end ? "justify-end" : ""}`}>
      {items.map((item) => (
        <MessageAttachmentChip key={item.id} attachment={item} />
      ))}
    </div>
  );
}

function UserBubble({ text, attachments }: { text: string; attachments: AttachmentDto[] }) {
  return (
    <div className="flex flex-col items-end gap-2">
      <Chips items={attachments} end />
      {text.trim() !== "" ? (
        <p dir="auto" className="max-w-[85%] whitespace-pre-wrap wrap-anywhere rounded-bubble bg-user-bubble px-4 py-2.5 font-sans text-prompt text-fg">
          {text}
        </p>
      ) : null}
    </div>
  );
}

function ReplyActions({ text, extra, latest }: { text: string; extra?: React.ReactNode; latest: boolean }) {
  const reveal = latest ? "" : " opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100";
  return (
    <div className={`-ms-1.5 flex items-center gap-0.5${reveal}`}>
      <CopyButton text={text} className={ACTION} />
      {extra}
    </div>
  );
}

function AssistantMessage({
  text,
  attachments,
  streaming = false,
  sources = [],
  messageId,
  extra,
  latest,
}: {
  text: string;
  attachments: AttachmentDto[];
  streaming?: boolean;
  sources?: MessageDto["sources"];
  messageId?: string;
  extra?: React.ReactNode;
  latest: boolean;
}) {
  return (
    <MessageIdProvider value={messageId}>
      <div className="group flex flex-col gap-3">
        {text !== "" ? (
          <div className="font-serif text-message text-fg">
            <Markdown text={text} streaming={streaming} />
          </div>
        ) : null}
        <Chips items={attachments} />
        <SourceChips sources={sources} />
        {!streaming ? <ReplyActions text={text} extra={extra} latest={latest} /> : null}
      </div>
    </MessageIdProvider>
  );
}

function LiveAssistant({ turn, latest }: { turn: LiveTurn; latest: boolean }) {
  const { t } = useLanguage();
  const live = turn.status === "pending" || turn.status === "streaming";
  return (
    <div>
      {turn.assistantText || turn.generated.length > 0 ? (
        <AssistantMessage
          text={turn.assistantText}
          attachments={turn.generated}
          sources={turn.sources}
          streaming={live}
          messageId={turn.assistantMessageId}
          extra={turn.assistantMessageId ? <FeedbackButtons messageId={turn.assistantMessageId} /> : null}
          latest={latest}
        />
      ) : null}
      {live && turn.approval ? <ApprovalCard key={turn.approval.id} approval={turn.approval} /> : null}
      {live ? <ProgressLine turn={turn} /> : null}
      {turn.status === "stopped" ? <p className="text-caption text-fg-muted">{t.chat.messageList.stopped}</p> : null}
      {turn.status === "error" ? (
        <p role="alert" className="mt-2 text-ui text-danger">
          {turn.error ?? t.chat.messageList.error}
        </p>
      ) : null}
    </div>
  );
}

function SummaryDivider() {
  const { t } = useLanguage();
  return (
    <div role="separator" className="flex items-center gap-3">
      <span className="h-px flex-1 bg-border" />
      <span className="text-caption text-fg-muted">{t.chat.messageList.summary}</span>
      <span className="h-px flex-1 bg-border" />
    </div>
  );
}

export function MessageList({
  conversationId,
  messages: pathMessages,
  turns: allTurns,
  summarizedThrough,
  initialFeedback,
}: {
  conversationId: string;
  messages: MessageDto[];
  turns: LiveTurn[];
  summarizedThrough: string | null;
  initialFeedback: FeedbackDto[];
}) {
  const { t } = useLanguage();
  const { messages, turns } = branchView(pathMessages, allTurns);
  const busy = allTurns.some((turn) => turn.status === "pending" || turn.status === "streaming");
  const live = visibleTurns(turns, messages);
  const dividerId = dividerAfter(summarizedThrough, allTurns);
  const liveReplyAt = live.findLastIndex((item) => item.showAssistant);
  const latestStoredId = liveReplyAt === -1 ? messages.findLast((m) => m.role === "assistant")?.id : undefined;
  return (
    <>
      <div aria-live="off" className="flex flex-col gap-6">
        {messages.map((message) => (
          <Fragment key={message.id}>
            {message.role === "user" ? (
              <SentUserMessage
                conversationId={conversationId}
                message={message}
                busy={busy}
                bubble={<UserBubble text={message.content} attachments={message.attachments} />}
              />
            ) : (
              <AssistantMessage
                text={message.content}
                attachments={message.attachments}
                sources={message.sources}
                messageId={message.id}
                latest={message.id === latestStoredId}
                extra={<AssistantActions conversationId={conversationId} message={message} busy={busy} feedback={initialFeedback.find((item) => item.messageId === message.id)} />}
              />
            )}
            {message.id === dividerId ? <SummaryDivider /> : null}
          </Fragment>
        ))}
        {live.map(({ turn, showUser, showAssistant }, index) => (
          <div key={turn.key} className="flex flex-col gap-6">
            {showUser ? <UserBubble text={turn.userText} attachments={turn.attachments} /> : null}
            {showAssistant ? <LiveAssistant turn={turn} latest={index === liveReplyAt} /> : null}
            {turn.assistantMessageId !== undefined && turn.assistantMessageId === dividerId ? (
              <SummaryDivider />
            ) : null}
          </div>
        ))}
      </div>
      <p role="status" className="sr-only">
        {allTurns.at(-1)?.status === "done" ? t.chat.messageList.complete : ""}
      </p>
    </>
  );
}
