import { useLanguage } from "@/hooks/use-language";
import { format } from "@/lib/i18n/dictionary";
import type { ReactElement, ReactNode } from "react";
import { isValidElement } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { HtmlPreview } from "@/components/chat/html-preview";
import { useArtifactPanel, useMessageId } from "@/components/chat/artifact-panel";
import { Button } from "@/components/ui/button";
import { CopyButton } from "@/components/chat/copy-button";
import { htmlTitle, isHtmlBlock } from "@/lib/chat/html";

interface CodeProps {
  className?: string;
  children?: ReactNode;
}

function codeProps(children: ReactNode): CodeProps | null {
  if (!isValidElement(children)) return null;
  return (children as ReactElement<CodeProps>).props;
}

function codeText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(codeText).join("");
  if (isValidElement(node)) return codeText((node as ReactElement<CodeProps>).props.children);
  return "";
}

function htmlSource(children: ReactNode): string | null {
  const props = codeProps(children);
  if (!props || !isHtmlBlock(props.className) || typeof props.children !== "string") return null;
  return props.children.replace(/\n$/, "");
}

function CodeBlock({ children }: { children: ReactNode }) {
  const props = codeProps(children);
  const language = /language-([\w+#.-]+)/.exec(props?.className ?? "")?.[1] ?? "";
  return (
    <div className="code-block">
      <div className="flex items-center justify-between ps-4 pe-1.5 pt-1.5 text-caption text-fg-muted">
        <span className="font-sans">{language}</span>
        <CopyButton text={codeText(props?.children).replace(/\n$/, "")} className="text-fg-muted hover:text-fg" />
      </div>
      <pre>{children}</pre>
    </div>
  );
}

function HtmlBuilding() {
  const { t } = useLanguage();
  return (
    <div
      role="status"
      className="my-3 flex items-center gap-2 rounded-lg border border-border px-4 py-3 text-ui text-fg-muted"
    >
      <span
        aria-hidden="true"
        className="size-3.5 animate-spin rounded-full border-2 border-border border-t-accent"
      />
      {t.chat.markdown.building}
    </div>
  );
}

function HtmlCard({ html }: { html: string }) {
  const { t } = useLanguage();
  const panel = useArtifactPanel();
  const messageId = useMessageId();
  const title = htmlTitle(html, t.chat.html);
  if (!panel) return <HtmlPreview html={html} title={title} />;
  return (
    <Button
      variant="ghost"
      size="default"
      aria-label={format(t.chat.markdown.open, { title })}
      onClick={(event) => panel.open(html, title, event.currentTarget, messageId)}
      className="my-3 flex h-auto w-full max-w-md items-center justify-start gap-3 rounded-lg border border-border px-4 py-3 text-start font-normal hover:bg-hover"
    >
      <span aria-hidden="true" className="font-mono text-ui text-accent">
        {"</>"}
      </span>
      <span className="min-w-0">
        <span className="block truncate text-ui font-medium text-fg">{title}</span>
        <span className="block text-caption text-fg-muted">{t.chat.markdown.interactive}</span>
      </span>
    </Button>
  );
}

function componentsFor(streaming: boolean): Components {
  return {
    a: ({ href, children }) => (
      <a href={href} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    ),
    pre: ({ children }) => {
      const html = htmlSource(children);
      if (html === null) return <CodeBlock>{children}</CodeBlock>;
      if (streaming) return <HtmlBuilding />;
      return <HtmlCard html={html} />;
    },
  };
}

// Stable component identities, so a re-render does not remount the HTML card (focus returns to it).
const STREAMING_COMPONENTS = componentsFor(true);
const DONE_COMPONENTS = componentsFor(false);

export function Markdown({ text, streaming = false }: { text: string; streaming?: boolean }) {
  return (
    <div className="markdown" dir="auto">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        disallowedElements={["img"]}
        unwrapDisallowed
        components={streaming ? STREAMING_COMPONENTS : DONE_COMPONENTS}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
