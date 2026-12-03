"use client";

import { format, type Dictionary } from "@/lib/i18n/dictionary";
import { useLanguage } from "@/hooks/use-language";
import { useState, type ReactNode } from "react";
import { Download } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { withPreviewCsp } from "@/lib/chat/html";
import { saveBlob } from "@/lib/download";

export interface DownloadTarget {
  html: string;
  title: string;
}

const PRINT_DELAY_MS = 800;
const PRINT_FRAME_TTL_MS = 60_000;

function fileName(title: string): string {
  return `${title.replace(/[^\w-]+/g, "-").replace(/^-|-$/g, "") || "page"}.html`;
}

export function downloadHtml({ html, title }: DownloadTarget) {
  saveBlob(new Blob([html], { type: "text/html" }), fileName(title));
}

// Printing uses the preview sandbox and CSP.
export function printPdf({ html, title }: DownloadTarget, artifactDownload: Dictionary["chat"]["artifactDownload"]) {
  const frame = document.createElement("iframe");
  frame.setAttribute("sandbox", "allow-scripts allow-modals");
  frame.title = format(artifactDownload.printTitle, { title });
  frame.style.cssText = "position:fixed;inset-inline-end:0;bottom:0;width:1024px;height:768px;border:0;visibility:hidden";
  const script = `<script>addEventListener("load",()=>setTimeout(()=>print(),${PRINT_DELAY_MS}))</script>`;
  frame.srcdoc = withPreviewCsp(html) + script;
  document.body.append(frame);
  window.setTimeout(() => frame.remove(), PRINT_FRAME_TTL_MS);
}

function MenuItem({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <Button
      variant="ghost"
      size="sm"
      role="menuitem"
      onClick={onClick}
      className="block h-auto w-full justify-start rounded-md px-3 py-1.5 text-start font-normal text-ui whitespace-normal text-fg hover:bg-hover"
    >
      {children}
    </Button>
  );
}

export function DownloadMenu({ target, buttonClass }: { target: DownloadTarget; buttonClass: string }) {
  const { t } = useLanguage();
  const [open, setOpen] = useState(false);
  const choose = (action: (target: DownloadTarget) => void) => {
    setOpen(false);
    action(target);
  };
  return (
    <div
      className="relative"
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !open) return;
        event.preventDefault();
        setOpen(false);
      }}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <Button
        variant="ghost"
        size="icon"
        aria-label={t.chat.artifactDownload.download}
        title={t.chat.artifactDownload.download}
        aria-haspopup="menu"
        aria-expanded={open}
        className={buttonClass}
        onClick={() => setOpen((value) => !value)}
      >
        <Download size={16} />
      </Button>
      {open ? (
        <div
          role="menu"
          className="absolute end-0 top-full z-10 mt-1 w-40 rounded-lg border border-border bg-surface p-1 shadow-lg"
        >
          <MenuItem onClick={() => choose(downloadHtml)}>{t.chat.artifactDownload.html}</MenuItem>
          <MenuItem onClick={() => choose((value) => printPdf(value, t.chat.artifactDownload))}>{t.chat.artifactDownload.pdf}</MenuItem>
        </div>
      ) : null}
    </div>
  );
}
