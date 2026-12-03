"use client";

import { useLanguage } from "@/hooks/use-language";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { withPreviewCsp } from "@/lib/chat/html";
import { copyText } from "@/lib/clipboard";

const BUTTON =
  "h-auto rounded-md border border-border px-2.5 py-1 font-normal text-caption text-fg hover:bg-hover aria-pressed:bg-bg-300";

export function Frame({ html, title, height }: { html: string; title: string; height: string }) {
  return (
    <iframe
      sandbox="allow-scripts allow-downloads"
      srcDoc={withPreviewCsp(html)}
      title={title}
      referrerPolicy="no-referrer"
      loading="lazy"
      className="w-full rounded-lg border border-border bg-white"
      style={{ height }}
    />
  );
}

export function PreviewDialog({
  html,
  title,
  onClose,
}: {
  html: string;
  title: string;
  onClose: () => void;
}) {
  const { t } = useLanguage();
  return (
    <Dialog
      open
      disablePointerDismissal
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent
        showCloseButton={false}
        aria-label={title}
        className="w-[min(96vw,72rem)] max-w-[min(96vw,72rem)] gap-0 rounded-lg border border-border bg-surface p-3 text-fg ring-0 sm:max-w-[min(96vw,72rem)]"
      >
        <div className="mb-2 flex justify-end">
          <Button variant="outline" size="sm" className={BUTTON} onClick={onClose}>
            {t.chat.htmlPreview.close}
          </Button>
        </div>
        <Frame html={html} title={title} height="90vh" />
      </DialogContent>
    </Dialog>
  );
}

export function HtmlPreview({ html, title }: { html: string; title: string }) {
  const { t } = useLanguage();
  const [mode, setMode] = useState<"preview" | "code">("preview");
  const [full, setFull] = useState(false);
  const [copied, setCopied] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);

  const copy = async () => {
    if (!(await copyText(html))) return;
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };
  const closeFull = () => {
    setFull(false);
    trigger.current?.focus();
  };

  return (
    <div className="my-3">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <div role="group" aria-label={t.chat.htmlPreview.view} className="flex gap-1">
          <Button
            variant="outline"
            size="sm"
            aria-label={t.chat.htmlPreview.showPreview}
            aria-pressed={mode === "preview"}
            className={BUTTON}
            onClick={() => setMode("preview")}
          >
            {t.chat.htmlPreview.preview}
          </Button>
          <Button
            variant="outline"
            size="sm"
            aria-label={t.chat.htmlPreview.showCode}
            aria-pressed={mode === "code"}
            className={BUTTON}
            onClick={() => setMode("code")}
          >
            {t.chat.htmlPreview.code}
          </Button>
        </div>
        <Button variant="outline" size="sm" aria-label={t.chat.htmlPreview.copyCode} className={BUTTON} onClick={() => void copy()}>
          {copied ? t.common.actions.copied : t.common.actions.copy}
        </Button>
        <Button
          ref={trigger}
          variant="outline"
          size="sm"
          aria-label={t.chat.htmlPreview.openFull}
          className={BUTTON}
          onClick={() => setFull(true)}
        >
          {t.chat.htmlPreview.full}
        </Button>
      </div>
      {mode === "preview" ? (
        <Frame html={html} title={title} height="480px" />
      ) : (
        <pre>
          <code>{html}</code>
        </pre>
      )}
      {full ? <PreviewDialog html={html} title={title} onClose={closeFull} /> : null}
    </div>
  );
}
