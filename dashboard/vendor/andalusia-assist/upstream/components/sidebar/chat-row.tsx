"use client";

import { format, textDirection } from "@/lib/i18n/dictionary";
import { useLanguage } from "@/hooks/use-language";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useRef, useState, type RefObject } from "react";
import { Dot, MoreHorizontal } from "@/components/icons";
import { ChatMenu, ConfirmDialog } from "@/components/sidebar/chat-menu";
import { useChatRowState } from "@/components/sidebar/use-chat-row-state";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { chatTitle } from "@/lib/chat/sidebar";
import type { ConversationDto } from "@/lib/types/api";

export const FADE =
  "fade-end group-hover:[--fade-size:56px] group-focus-within:[--fade-size:56px] group-data-[open=true]:[--fade-size:56px] pointer-coarse:[--fade-size:56px]";

export function MoreButton({
  label,
  expanded,
  buttonRef,
  onClick,
}: {
  label: string;
  expanded: boolean;
  buttonRef: RefObject<HTMLButtonElement | null>;
  onClick: () => void;
}) {
  return (
    <Button
      ref={buttonRef}
      type="button"
      variant="ghost"
      aria-label={label}
      aria-haspopup="menu"
      aria-expanded={expanded}
      onClick={onClick}
     className="absolute top-[5px] end-1 size-6 gap-0 px-0 rounded-md text-fg-muted opacity-0 group-focus-within:opacity-100 group-hover:opacity-100 hover:bg-hover aria-expanded:bg-hover aria-expanded:text-fg-muted aria-expanded:opacity-100 pointer-coarse:opacity-100"
    >
      <MoreHorizontal />
    </Button>
  );
}

export function InlineName({
  initial,
  label,
  max,
  onSave,
  onCancel,
}: {
  initial: string;
  label: string;
  max: number;
  onSave: (value: string) => Promise<string | null>;
  onCancel: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const settled = useRef(false);

  const submit = async (value: string) => {
    if (settled.current) return;
    settled.current = true;
    const trimmed = value.trim();
    if (trimmed === "" || trimmed === initial.trim()) return onCancel();
    const message = await onSave(trimmed);
    if (message === null) return;
    settled.current = false;
    setError(message);
  };

  return (
    <div className="px-1">
      <Input
        autoFocus
        aria-label={label}
        defaultValue={initial}
        maxLength={max}
        onFocus={(event) => event.currentTarget.select()}
        onKeyDown={(event) => {
          if (event.key === "Enter") void submit(event.currentTarget.value);
          else if (event.key === "Escape") {
            event.stopPropagation();
            settled.current = true;
            onCancel();
          }
        }}
        onBlur={(event) => {
          if (error) onCancel();
          else void submit(event.currentTarget.value);
        }}
       className="rounded-md border-border bg-page px-2 py-0 text-ui text-fg md:text-ui dark:bg-page"
      />
      {error ? (
        <p role="alert" className="py-1 text-caption text-danger">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export function ChatRow({
  conversation,
  onNavigate,
}: {
  conversation: ConversationDto;
  onNavigate: () => void;
}) {
  const { t } = useLanguage();
  const pathname = usePathname();
  const router = useRouter();
  const href = `/chat/${conversation.id}`;
  const active = pathname === href;
  const title = chatTitle(conversation, t.shell.sidebar);
  const row = useChatRowState(conversation, () => {
    if (active) router.push("/");
  });
  const { buttonRef, anchor, toggleMenu, closeMenu, editing, setEditing, confirming, setConfirming } = row;
  const { deleteError, busy, saveTitle, confirmDelete, askDelete } = row;

  if (editing) {
    return (
      <li>
        <InlineName
          initial={conversation.title}
          label={t.shell.chatRow.chatTitle}
          max={200}
          onSave={saveTitle}
          onCancel={() => setEditing(false)}
        />
      </li>
    );
  }

  return (
    <li className="group relative" data-open={anchor !== null}>
      <Link
        href={href}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
       className={`flex h-[34px] items-center gap-2 rounded-lg px-2.5 text-[14px] leading-[22px] font-normal ${
          active ? "bg-hover text-fg" : anchor ? "bg-hover text-fg/85" : "text-fg/85 hover:bg-hover"
        }`}
      >
        <span aria-hidden="true" className="flex size-[18px] shrink-0 items-center justify-center text-fg-muted/70">
          <Dot size={13} />
        </span>
        <span dir={textDirection(title)} className={`min-w-0 flex-1 overflow-hidden whitespace-nowrap ${FADE}`}>{title}</span>
      </Link>
      <MoreButton
        label={format(t.shell.chatRow.optionsForName, { name: title })}
        expanded={anchor !== null}
        buttonRef={buttonRef}
        onClick={toggleMenu}
      />
      {anchor ? (
        <ChatMenu
          conversation={conversation}
          anchor={anchor}
          anchorRef={buttonRef}
          onClose={closeMenu}
          onRename={() => setEditing(true)}
          onDelete={askDelete}
        />
      ) : null}
      {confirming ? (
        <ConfirmDialog
          title={t.shell.chatRow.deleteChatQuestion}
          body={title}
          confirmLabel={t.common.actions.delete}
          error={deleteError}
          busy={busy}
          onConfirm={() => void confirmDelete()}
          onCancel={() => setConfirming(false)}
        />
      ) : null}
    </li>
  );
}
