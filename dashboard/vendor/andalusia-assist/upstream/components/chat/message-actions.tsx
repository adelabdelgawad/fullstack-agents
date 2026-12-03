"use client";

import { useLanguage } from "@/hooks/use-language";

import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { selectBranch } from "@/app/(app)/chat/actions";
import { useTurns } from "@/components/chat/chat-provider";
import { FeedbackButtons } from "@/components/chat/feedback-buttons";
import { ACTION, ModelMenu } from "@/components/chat/retry-menu";
import { Retry as RetryIcon } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { siblingPosition } from "@/lib/chat/branches";
import type { FeedbackDto, MessageDto } from "@/lib/types/api";

export { ACTION };

interface Props {
  conversationId: string;
  message: MessageDto;
  busy: boolean;
}

function Note({ message }: { message: string | null }) {
  return message ? (
    <span role="alert" className="px-1 text-caption text-danger">
      {message}
    </span>
  ) : null;
}

function BranchSwitcher({ conversationId, message, busy }: Props) {
  const { t } = useLanguage();
  const router = useRouter();
  const { resetTurns } = useTurns();
  const [error, setError] = useState<string | null>(null);
  const [switching, setSwitching] = useState(false);
  const position = siblingPosition(message);
  if (position.count < 2) return null;

  const go = async (leafId: string | undefined) => {
    if (!leafId) return;
    setSwitching(true);
    setError(null);
    const result = await selectBranch(conversationId, leafId);
    setSwitching(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    resetTurns(conversationId);
    router.refresh();
  };
  const off = busy || switching;
  return (
    <>
      <span className="inline-flex items-center text-caption text-fg-muted">
        <Button type="button" variant="ghost" size="icon" aria-label={t.chat.messageActions.previous} disabled={off || position.previous === undefined} onClick={() => void go(position.previous)} className={ACTION}>
          <span className="rtl:rotate-180">‹</span>
        </Button>
        <span aria-live="polite">
          {position.index} / {position.count}
        </span>
        <Button type="button" variant="ghost" size="icon" aria-label={t.chat.messageActions.next} disabled={off || position.next === undefined} onClick={() => void go(position.next)} className={ACTION}>
          <span className="rtl:rotate-180">›</span>
        </Button>
      </span>
      <Note message={error} />
    </>
  );
}

/** A sent message with the version switcher of earlier edits; `bubble` is the read-only view. */
export function SentUserMessage({ conversationId, message, busy, bubble }: Props & { bubble: ReactNode }) {
  return (
    <div className="flex flex-col items-end gap-1">
      {bubble}
      <div className="flex items-center gap-0.5">
        <BranchSwitcher conversationId={conversationId} message={message} busy={busy} />
      </div>
    </div>
  );
}

/** Version switcher, Retry and retry-with-another-model for a stored reply. */
export function AssistantActions({ conversationId, message, busy, feedback }: Props & { feedback?: FeedbackDto }) {
  const { t } = useLanguage();
  const { retry, webSearch } = useTurns();
  const [error, setError] = useState<string | null>(null);
  const userId = message.parentId;
  const run = async (model?: string) => {
    if (!userId) return;
    setError(null);
    const result = await retry(conversationId, userId, model, message.sources.length > 0, webSearch);
    if (!result.started) setError(result.message);
  };
  return (
    <>
      <FeedbackButtons messageId={message.id} initialFeedback={feedback} />
      <BranchSwitcher conversationId={conversationId} message={message} busy={busy} />
      {userId ? (
        <>
          <Button type="button" variant="ghost" size="icon" aria-label={t.common.actions.retry} disabled={busy} onClick={() => void run()} className={ACTION}>
            <RetryIcon size={16} />
          </Button>
          <ModelMenu disabled={busy} onPick={(model) => void run(model)} />
        </>
      ) : null}
      <Note message={error} />
    </>
  );
}
