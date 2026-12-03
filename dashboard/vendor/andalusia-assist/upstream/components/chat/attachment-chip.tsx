"use client";

import { useLanguage } from "@/hooks/use-language";
import { format } from "@/lib/i18n/dictionary";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  MAX_FILES,
  checkFile,
  contentUrl,
  formatSize,
  uploadAttachment,
} from "@/lib/chat/attachments";
import { PreviewDialog } from "@/components/chat/html-preview";
import { Button } from "@/components/ui/button";
import { isHtmlFile } from "@/lib/chat/html";
import { localKey } from "@/lib/chat/keys";
import type { AttachmentDto } from "@/lib/types/api";

export interface Chip {
  key: string;
  name: string;
  sizeBytes: number;
  state: "uploading" | "ready" | "failed";
  attachment?: AttachmentDto;
  reason?: string;
}

export function useAttachmentChips() {
  const { t } = useLanguage();
  const [chips, setChips] = useState<Chip[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const chipsRef = useRef<Chip[]>([]);
  const controllers = useRef(new Map<string, AbortController>());

  const update = useCallback((change: (previous: Chip[]) => Chip[]) => {
    chipsRef.current = change(chipsRef.current);
    setChips(chipsRef.current);
  }, []);

  useEffect(() => {
    const active = controllers.current;
    return () => {
      for (const controller of active.values()) controller.abort();
    };
  }, []);

  const startUpload = useCallback(
    async (key: string, file: File) => {
      const controller = new AbortController();
      controllers.current.set(key, controller);
      const result = await uploadAttachment(file, controller.signal);
      if (controllers.current.get(key) !== controller) return;
      controllers.current.delete(key);
      update((previous) =>
        previous.map((chip) =>
          chip.key !== key
            ? chip
            : result.ok
              ? { ...chip, state: "ready", attachment: result.attachment }
              : { ...chip, state: "failed", reason: result.message },
        ),
      );
    },
    [update],
  );

  const add = useCallback(
    (files: File[]) => {
      const room = Math.max(0, MAX_FILES - chipsRef.current.length);
      setNotice(files.length > room ? format(t.chat.attachmentChip.tooMany, { count: MAX_FILES }) : null);
      for (const file of files.slice(0, room)) {
        const key = localKey();
        const problem = checkFile(file);
        const chip: Chip = {
          key,
          name: file.name,
          sizeBytes: file.size,
          state: problem ? "failed" : "uploading",
          reason: problem ?? undefined,
        };
        update((previous) => [...previous, chip]);
        if (!problem) void startUpload(key, file);
      }
    },
    [startUpload, update, t.chat.attachmentChip.tooMany],
  );

  const remove = useCallback(
    (key: string) => {
      controllers.current.get(key)?.abort();
      controllers.current.delete(key);
      setNotice(null);
      update((previous) => previous.filter((chip) => chip.key !== key));
    },
    [update],
  );

  const takeReady = useCallback((): Chip[] => {
    const ready = chipsRef.current.filter((chip) => chip.state === "ready");
    setNotice(null);
    update((previous) => previous.filter((chip) => chip.state !== "ready"));
    return ready;
  }, [update]);

  const restore = useCallback(
    (ready: Chip[]) => update((previous) => [...ready, ...previous]),
    [update],
  );

  return {
    chips,
    notice,
    add,
    remove,
    takeReady,
    restore,
    readyCount: chips.filter((chip) => chip.state === "ready").length,
    uploading: chips.some((chip) => chip.state === "uploading"),
  };
}

const CHIP =
  "inline-flex max-w-full items-center gap-2 rounded-lg border border-border bg-surface px-3 py-1.5 text-ui text-fg";

function FileIcon() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" fill="none" aria-hidden="true" className="shrink-0 text-fg-muted">
      <path
        d="M4 1.75h5l3 3v9.5H4z M9 1.75v3h3"
        stroke="currentColor"
        strokeWidth="1.3"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function Spinner() {
  return (
    <span
      aria-hidden="true"
      className="inline-block size-4 shrink-0 animate-spin rounded-full border-2 border-border border-t-accent"
    />
  );
}

function Label({ name, detail }: { name: string; detail?: string }) {
  return (
    <>
      <span title={name} className="min-w-0 max-w-[16rem] truncate">
        {name}
      </span>
      {detail ? <span className="shrink-0 text-caption text-fg-muted">{detail}</span> : null}
    </>
  );
}

const MAX_PREVIEW_BYTES = 5 * 1024 * 1024;

function PreviewButton({ attachment }: { attachment: AttachmentDto }) {
  const { t } = useLanguage();
  const [html, setHtml] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  const open = async () => {
    setNote(null);
    if (attachment.sizeBytes > MAX_PREVIEW_BYTES) {
      setNote(t.chat.attachmentChip.tooLarge);
      return;
    }
    try {
      const response = await fetch(contentUrl(attachment.id), { credentials: "same-origin" });
      if (!response.ok) throw new Error("preview failed");
      const text = await response.text();
      if (text.length > MAX_PREVIEW_BYTES) setNote(t.chat.attachmentChip.tooLarge);
      else setHtml(text);
    } catch {
      setNote(t.chat.attachmentChip.failed);
    }
  };

  return (
    <>
      <Button
        ref={trigger}
        type="button"
        variant="ghost"
        aria-label={format(t.chat.attachmentChip.previewName, { name: attachment.name })}
        onClick={() => void open()}
        className={`${CHIP} h-auto justify-start font-normal hover:bg-hover dark:hover:bg-hover`}
      >
        {t.chat.attachmentChip.preview}
      </Button>
      {note ? (
        <span role="alert" className="text-caption text-danger">
          {note}
        </span>
      ) : null}
      {html !== null ? (
        <PreviewDialog
          html={html}
          title={attachment.name}
          onClose={() => {
            setHtml(null);
            trigger.current?.focus();
          }}
        />
      ) : null}
    </>
  );
}

export function MessageAttachmentChip({ attachment }: { attachment: AttachmentDto }) {
  const { t } = useLanguage();
  const link = (
    <a
      href={contentUrl(attachment.id)}
      download
      aria-label={format(t.chat.attachmentChip.download, { name: attachment.name })}
      className={`${CHIP} hover:bg-hover`}
    >
      <FileIcon />
      <Label name={attachment.name} detail={formatSize(attachment.sizeBytes)} />
      {attachment.kind === "generated" ? (
        <span className="shrink-0 rounded bg-bg-300 px-1.5 text-caption text-fg-secondary">
          {t.chat.attachmentChip.generated}
        </span>
      ) : null}
    </a>
  );
  if (attachment.kind !== "generated" || !isHtmlFile(attachment.name)) return link;
  return (
    <span className="inline-flex max-w-full flex-wrap items-center gap-2">
      {link}
      <PreviewButton attachment={attachment} />
    </span>
  );
}

export type ComposerChipState =
  | { status: "uploading" }
  | { status: "ready"; sizeBytes: number }
  | { status: "failed"; reason: string; sizeBytes: number };

export function ComposerAttachmentChip({
  name,
  state,
  onRemove,
}: {
  name: string;
  state: ComposerChipState;
  onRemove: () => void;
}) {
  const { t } = useLanguage();
  const failed = state.status === "failed";
  return (
    <li className="flex max-w-full flex-col">
      <span
        aria-busy={state.status === "uploading"}
        className={`${CHIP} ${failed ? "border-danger bg-danger-tint" : ""}`}
      >
        {state.status === "uploading" ? <Spinner /> : <FileIcon />}
        <Label name={name} detail={state.status === "uploading" ? undefined : formatSize(state.sizeBytes)} />
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          aria-label={format(t.chat.attachmentChip.remove, { name })}
          onClick={onRemove}
          className="-me-1 inline-flex size-5 shrink-0 items-center justify-center rounded text-fg-muted hover:bg-hover hover:text-fg dark:hover:bg-hover"
        >
          <svg viewBox="0 0 16 16" width="12" height="12" fill="none" aria-hidden="true">
            <path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
          </svg>
        </Button>
      </span>
      {failed ? (
        <p role="alert" className="px-1 pt-0.5 text-caption text-danger">
          {state.reason}
        </p>
      ) : null}
    </li>
  );
}
