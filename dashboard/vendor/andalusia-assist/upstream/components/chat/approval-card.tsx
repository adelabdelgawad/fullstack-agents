"use client";

import { useLanguage } from "@/hooks/use-language";
import { format } from "@/lib/i18n/dictionary";
import { useEffect, useId, useRef, useState } from "react";
import { useTurns } from "@/components/chat/chat-provider";
import { Button } from "@/components/ui/button";
import { approvalInputText } from "@/lib/chat/turns";
import type { Approval, ApprovalDecision } from "@/lib/types/api";

const BUTTON =
  "h-8 rounded-md border border-border bg-transparent px-3 text-ui font-normal text-fg hover:bg-hover dark:bg-transparent dark:hover:bg-hover disabled:opacity-50";
const PRIMARY =
  "h-8 rounded-md bg-accent px-3 text-ui font-normal text-on-accent hover:bg-accent-hover disabled:opacity-50";
const COLLAPSED_LINES = 6;

function decisionFor(event: React.KeyboardEvent): ApprovalDecision | null {
  if (event.key === "Escape") return "deny";
  if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey)) return null;
  return event.shiftKey ? "always" : "once";
}

export function ApprovalCard({ approval }: { approval: Approval }) {
  const { t } = useLanguage();
  const { answerApproval } = useTurns();
  const [posting, setPosting] = useState(false);
  const [failed, setFailed] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const cardRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const descriptionId = useId();
  const input = approvalInputText(approval.input);
  const long = input.split("\n").length > COLLAPSED_LINES;

  useEffect(() => {
    cardRef.current?.focus();
  }, []);

  const answer = async (decision: ApprovalDecision) => {
    if (posting) return;
    setPosting(true);
    setFailed(false);
    const result = await answerApproval(approval.id, decision);
    if (result === "failed") {
      setFailed(true);
      setPosting(false);
      cardRef.current?.focus();
    }
  };

  const onKeyDown = (event: React.KeyboardEvent) => {
    const decision = decisionFor(event);
    if (!decision) return;
    event.preventDefault();
    void answer(decision);
  };

  const title = format(approval.connectorName ? t.chat.approvalCard.connectorTool : t.chat.approvalCard.tool, { tool: approval.tool, name: approval.connectorName ?? "" });
  return (
    <div
      ref={cardRef}
      role="alertdialog"
      tabIndex={-1}
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      onKeyDown={onKeyDown}
      className="my-3 flex flex-col gap-3 rounded-lg border border-border bg-surface p-4 outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <p id={titleId} className="font-sans text-ui font-medium text-fg">
        {title}
      </p>
      <div id={descriptionId} className="flex flex-col gap-2">
        {approval.description ? (
          <p className="whitespace-pre-wrap break-words text-ui text-fg-muted">{approval.description}</p>
        ) : null}
        {input ? (
          <>
            <pre
              className={`overflow-auto whitespace-pre-wrap break-words rounded-md bg-hover p-2 font-mono text-caption text-fg ${
                expanded ? "" : "max-h-[6lh]"
              }`}
            >
              {input}
            </pre>
            {long ? (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-auto self-start px-0 text-caption font-normal text-fg-muted hover:bg-transparent hover:text-fg dark:hover:bg-transparent aria-expanded:bg-transparent"
                aria-expanded={expanded}
                onClick={() => setExpanded((value) => !value)}
              >
                {expanded ? t.chat.approvalCard.less : t.chat.approvalCard.more}
              </Button>
            ) : null}
          </>
        ) : null}
      </div>
      {failed ? (
        <p role="alert" className="text-ui text-danger">
          {t.chat.approvalCard.failed}
        </p>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          className={BUTTON}
          disabled={posting}
          title={t.chat.approvalCard.escape}
          aria-keyshortcuts="Escape"
          onClick={() => void answer("deny")}
        >
          {t.chat.approvalCard.deny}
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className={BUTTON}
          disabled={posting}
          title={t.chat.approvalCard.alwaysShortcut}
          aria-keyshortcuts="Control+Shift+Enter"
          onClick={() => void answer("always")}
        >
          {t.chat.approvalCard.always}
        </Button>
        <Button
          type="button"
          variant="default"
          size="sm"
          className={PRIMARY}
          disabled={posting}
          title={t.chat.approvalCard.onceShortcut}
          aria-keyshortcuts="Control+Enter"
          onClick={() => void answer("once")}
        >
          {t.chat.approvalCard.once}
        </Button>
      </div>
    </div>
  );
}
