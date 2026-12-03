"use client";

import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useLanguage } from "@/hooks/use-language";
import { DownloadMenu } from "@/components/chat/artifact-download";
import { Frame, PreviewDialog } from "@/components/chat/html-preview";
import { ShareButton } from "@/components/chat/share-dialog";
import { Check, Close, Code, Copy, Expand, Eye } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { copyText } from "@/lib/clipboard";

export interface Artifact {
  html: string;
  title: string;
  messageId?: string;
}

export interface ArtifactPanel {
  open: (html: string, title: string, trigger?: HTMLElement | null, messageId?: string) => void;
  close: () => void;
  current: Artifact | null;
}

const ArtifactContext = createContext<ArtifactPanel | null>(null);

export const ArtifactProvider = ArtifactContext.Provider;

const MessageIdContext = createContext<string | undefined>(undefined);

export const MessageIdProvider = MessageIdContext.Provider;

export function useMessageId(): string | undefined {
  return useContext(MessageIdContext);
}

export function useArtifactPanel(): ArtifactPanel | null {
  return useContext(ArtifactContext);
}

export function useArtifactState(): ArtifactPanel {
  const [current, setCurrent] = useState<Artifact | null>(null);
  const trigger = useRef<HTMLElement | null>(null);
  const open = useCallback(
    (html: string, title: string, from?: HTMLElement | null, messageId?: string) => {
      trigger.current = from ?? null;
      setCurrent({ html, title, messageId });
    },
    [],
  );
  const close = useCallback(() => {
    setCurrent(null);
    trigger.current?.focus();
    trigger.current = null;
  }, []);
  return useMemo(() => ({ open, close, current }), [open, close, current]);
}

type Mode = "preview" | "code";

const ICON_BUTTON =
  "inline-flex size-8 items-center justify-center rounded-md text-fg-muted hover:bg-hover hover:text-fg aria-pressed:bg-bg-300 aria-pressed:text-fg";

function IconButton({
  label,
  pressed,
  onClick,
  children,
}: {
  label: string;
  pressed?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={label}
      title={label}
      aria-pressed={pressed}
      className={ICON_BUTTON}
      onClick={onClick}
    >
      {children}
    </Button>
  );
}

function PanelHeader(props: {
  shareable: boolean;
  artifact: Artifact;
  mode: Mode;
  onMode: (mode: Mode) => void;
  onFull: () => void;
  onClose: () => void;
}) {
  const { t } = useLanguage();
  const { artifact, mode, onMode } = props;
  const [copied, setCopied] = useState(false);
  const copy = () =>
    void copyText(artifact.html).then((ok) => {
      if (!ok) return;
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    });
  return (
    <div className="flex items-center gap-1 border-b border-border px-3 py-1.5">
      <Code size={16} className="me-1 text-accent" />
      <h2 className="min-w-0 flex-1 truncate text-ui font-medium text-fg">{artifact.title}</h2>
      <div role="group" aria-label={t.chat.artifactPanel.view} className="me-1 flex rounded-lg border border-border p-0.5">
        <IconButton label={t.chat.artifactPanel.preview} pressed={mode === "preview"} onClick={() => onMode("preview")}>
          <Eye size={16} />
        </IconButton>
        <IconButton label={t.chat.artifactPanel.code} pressed={mode === "code"} onClick={() => onMode("code")}>
          <Code size={16} />
        </IconButton>
      </div>
      {props.shareable && artifact.messageId ? (
        <ShareButton messageId={artifact.messageId} html={artifact.html} title={artifact.title} />
      ) : null}
      <IconButton label={copied ? t.common.actions.copied : t.chat.artifactPanel.copyCode} onClick={copy}>
        {copied ? <Check size={16} /> : <Copy size={16} />}
      </IconButton>
      <DownloadMenu target={artifact} buttonClass={ICON_BUTTON} />
      <IconButton label={t.chat.artifactPanel.full} onClick={props.onFull}>
        <Expand size={16} />
      </IconButton>
      <IconButton label={t.chat.artifactPanel.close} onClick={props.onClose}>
        <Close size={16} />
      </IconButton>
    </div>
  );
}

function PanelBody({ artifact, onClose, shareable }: { artifact: Artifact; onClose: () => void; shareable: boolean }) {
  const [mode, setMode] = useState<Mode>("preview");
  const [full, setFull] = useState(false);
  return (
    <>
      <PanelHeader
        shareable={shareable}
        artifact={artifact}
        mode={mode}
        onMode={setMode}
        onFull={() => setFull(true)}
        onClose={onClose}
      />
      <div className="min-h-0 flex-1 overflow-auto p-3">
        {mode === "preview" ? (
          <Frame html={artifact.html} title={artifact.title} height="100%" />
        ) : (
          <pre>
            <code>{artifact.html}</code>
          </pre>
        )}
      </div>
      {full ? (
        <PreviewDialog html={artifact.html} title={artifact.title} onClose={() => setFull(false)} />
      ) : null}
    </>
  );
}

export function ArtifactPanelView({ panel, shareable = true }: { panel: ArtifactPanel; shareable?: boolean }) {
  const ref = useRef<HTMLElement>(null);
  const { current, close } = panel;
  const active = current !== null;
  useEffect(() => {
    if (!active) return;
    ref.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (document.querySelector("dialog[open]")) return;
      close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, close]);
  if (!current) return null;
  return (
    <aside
      ref={ref}
      tabIndex={-1}
      aria-label={current.title}
      className="fixed inset-0 z-50 flex flex-col bg-surface outline-none lg:static lg:z-auto lg:h-full lg:w-[58%] lg:shrink-0 lg:border-s lg:border-border"
    >
      <PanelBody key={current.html} artifact={current} onClose={close} shareable={shareable} />
    </aside>
  );
}
