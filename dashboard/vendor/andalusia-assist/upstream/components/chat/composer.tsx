"use client";

import { useLanguage } from "@/hooks/use-language";
import { format } from "@/lib/i18n/dictionary";
import { useEffect, useRef, useState } from "react";
import { ReconnectBanner, type ReconnectConnection } from "@/components/chat/reconnect-banner";
import { AddMenu } from "@/components/chat/add-menu";
import { PromptPicker, usePromptPicker } from "@/components/chat/prompt-picker";
import { ComposerLimitNote, useLimitReached } from "@/components/chat/composer-limit-note";
import { Close } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ComposerInput, type ComposerInputHandle } from "@/components/chat/composer-input";
import type { SkillDto, UserConnectorDto } from "@/lib/types/api";
import { ComposerAttachmentChip, type Chip, type ComposerChipState } from "@/components/chat/attachment-chip";

export interface ComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onStop: () => void;
  streaming: boolean;
  disabled: boolean;
  autoFocus?: boolean;
  picker: React.ReactNode;
  chips: Chip[];
  canSend: boolean;
  onFiles: (files: File[]) => void;
  onRemoveChip: (key: string) => void;
  skills: SkillDto[];
  connectors: UserConnectorDto[];
  skill: string | null;
  onSkill: (name: string | null) => void;
  knowledge: boolean;
  onKnowledge: (on: boolean) => void;
  webSearch: boolean;
  onWebSearch: (on: boolean) => void;
}

function chipState(chip: Chip): ComposerChipState {
  if (chip.state === "uploading") return { status: "uploading" };
  if (chip.state === "failed") {
    return {
      status: "failed",
      reason: chip.reason ?? "",
      sizeBytes: chip.sizeBytes,
    };
  }
  return { status: "ready", sizeBytes: chip.sizeBytes };
}

function SendIcon() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" fill="none" aria-hidden="true">
      <path
        d="M8 13V3m0 0L3.5 7.5M8 3l4.5 4.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function StopIcon() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
      <rect x="4" y="4" width="8" height="8" rx="1.5" fill="currentColor" />
    </svg>
  );
}

export function Composer({
  value,
  onChange,
  onSubmit,
  onStop,
  streaming,
  disabled,
  autoFocus,
  picker,
  chips,
  canSend,
  onFiles,
  onRemoveChip,
  skills,
  connectors,
  skill,
  onSkill,
  knowledge,
  onKnowledge,
  webSearch,
  onWebSearch,
}: ComposerProps) {
  const { t } = useLanguage();
  const textareaRef = useRef<ComposerInputHandle>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const stopFocused = useRef(false);
  const limited = useLimitReached();
  const prompts = usePromptPicker(value, onChange);
  const [reconnect, setReconnect] = useState<ReconnectConnection | null>(null);

  useEffect(() => {
    if (disabled) return;
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
      if (event.key.toLowerCase() !== "u") return;
      event.preventDefault();
      fileInputRef.current?.click();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [disabled]);

  useEffect(() => {
    if (!streaming && stopFocused.current) {
      stopFocused.current = false;
      textareaRef.current?.focus();
    }
  }, [streaming]);

  return (
    <div className="w-full max-w-chat">
      <ComposerLimitNote />
      <div
        onDragOver={(event) => {
          if (!disabled && event.dataTransfer.types.includes("Files")) event.preventDefault();
        }}
        onDrop={(event) => {
          if (disabled || event.dataTransfer.files.length === 0) return;
          event.preventDefault();
          onFiles(Array.from(event.dataTransfer.files));
        }}
        className="relative rounded-composer border border-composer-border bg-composer p-3 shadow-sm focus-within:border-composer-border-focus"
      >
        <PromptPicker picker={prompts} />
        {reconnect ? <ReconnectBanner key={reconnect.connectorId} connection={reconnect} onDismiss={() => setReconnect(null)} /> : null}
        {skill ? (
          <div className="mb-2 flex">
            <span className="inline-flex items-center gap-1 rounded-md bg-hover px-2 py-1 text-caption text-fg">
              {format(t.chat.composer.skill, { skill })}
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                aria-label={t.chat.composer.removeSkill}
                onClick={() => onSkill(null)}
                className="size-auto rounded text-fg-muted hover:bg-transparent hover:text-fg dark:hover:bg-transparent"
              >
                <Close size={12} />
              </Button>
            </span>
          </div>
        ) : null}
        {chips.length > 0 ? (
          <ul aria-label={t.chat.composer.attachments} className="mb-2 flex flex-wrap gap-2">
            {chips.map((chip) => (
              <ComposerAttachmentChip
                key={chip.key}
                name={chip.name}
                state={chipState(chip)}
                onRemove={() => onRemoveChip(chip.key)}
              />
            ))}
          </ul>
        ) : null}
        <Input
          ref={fileInputRef}
          type="file"
          multiple
          hidden
          tabIndex={-1}
          onChange={(event) => {
            onFiles(Array.from(event.target.files ?? []));
            event.target.value = "";
          }}
        />
        <div className="flex items-end gap-2">
          <AddMenu
            skills={skills}
            connectors={connectors}
            skill={skill}
            onSkill={onSkill}
            knowledge={knowledge}
            onKnowledge={onKnowledge}
            webSearch={webSearch}
            onWebSearch={onWebSearch}
            onUpload={() => fileInputRef.current?.click()}
            disabled={disabled}
          />
          <Label htmlFor="composer-input" className="sr-only">
            {t.chat.composer.message}
          </Label>
          <ComposerInput
            id="composer-input"
            ref={textareaRef}
            value={value}
            autoFocus={autoFocus}
            disabled={disabled}
            placeholder={disabled ? t.chat.composer.noModels : t.chat.composer.write}
            aria-controls={prompts.open ? prompts.id : undefined}
            aria-activedescendant={prompts.open && prompts.matches.length ? `${prompts.id}-${prompts.active}` : undefined}
            onChange={prompts.change}
            onKeyDown={prompts.keyDown}
            onReconnect={setReconnect}
            onEnter={() => {
              if (canSend && !streaming && !disabled && !limited) onSubmit();
            }}
            className="block field-sizing-fixed max-h-[200px] min-h-8 w-full resize-none rounded-none border-0 bg-transparent px-1 py-1 text-prompt text-fg outline-none placeholder:text-fg-muted focus-visible:shadow-none focus-visible:outline-none md:text-prompt dark:bg-transparent disabled:cursor-auto disabled:bg-transparent disabled:opacity-100 dark:disabled:bg-transparent"
          />
          {streaming ? (
            <Button
              type="button"
              variant="default"
              size="icon"
              aria-label={t.chat.composer.stop}
              onClick={onStop}
              onFocus={() => {
                stopFocused.current = true;
              }}
              onBlur={(event) => {
                if (event.currentTarget.isConnected) stopFocused.current = false;
              }}
              className="inline-flex size-8 shrink-0 items-center justify-center rounded-md bg-accent text-on-accent hover:bg-accent-hover"
            >
              <StopIcon />
            </Button>
          ) : (
            <Button
              type="button"
              variant="default"
              size="icon"
              aria-label={t.chat.composer.send}
              disabled={!canSend || disabled || limited}
              onClick={onSubmit}
              className="inline-flex size-8 shrink-0 items-center justify-center rounded-md bg-accent text-on-accent hover:bg-accent-hover disabled:opacity-40"
            >
              <SendIcon />
            </Button>
          )}
        </div>
      </div>
      <div className="mt-1.5 flex justify-end">{picker}</div>
    </div>
  );
}
