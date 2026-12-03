import { useLanguage } from "@/hooks/use-language";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { copyText } from "@/lib/clipboard";

function CopyIcon({ copied }: { copied: boolean }) {
  return (
    <svg
      viewBox="0 0 16 16"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.3"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {copied ? (
        <path d="M3.5 8.5l3 3 6-7" />
      ) : (
        <>
          <rect x="5.5" y="5.5" width="8" height="8" rx="1.5" />
          <path d="M10.5 5.5v-1a1.5 1.5 0 00-1.5-1.5H4.5A1.5 1.5 0 003 4.5V9a1.5 1.5 0 001.5 1.5h1" />
        </>
      )}
    </svg>
  );
}

export function CopyButton({ text, className }: { text: string; className: string }) {
  const { t } = useLanguage();
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const copy = () => {
    void copyText(text).then((ok) => {
      if (!ok) return;
      setCopied(true);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), 2000);
    });
  };
  const label = copied ? t.common.actions.copied : t.common.actions.copy;
  return (
    <Button variant="ghost" size="icon-sm" aria-label={label} title={label} onClick={copy} className={className}>
      <CopyIcon copied={copied} />
    </Button>
  );
}
