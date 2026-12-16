import { memo, useEffect, useId, useRef, useState } from "react";
import { Check, Copy, Ellipsis, FileText, X } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { writeClipboard } from "../../lib/clipboard";

export const ReplyMarkdown = memo(function ReplyMarkdown({ text }: { text: string }) {
  return (
    <div className="reply-prose" dir="auto">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          img: ({ alt }) => <span>{alt}</span>,
          a: ({ href, children }) =>
            href && /^https?:\/\//i.test(href) ? (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
});

function CopyButton({ text, content = false }: { text: string; content?: boolean }) {
  const [status, setStatus] = useState("");
  useEffect(() => {
    if (!status) return;
    const timer = setTimeout(() => setStatus(""), 1800);
    return () => clearTimeout(timer);
  }, [status]);
  const label = status || (content ? "Copy content" : "Copy response");
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      onClick={async () => {
        setStatus((await writeClipboard(text).catch(() => false)) ? "Copied" : "Copy failed");
      }}
    >
      {status === "Copied" ? <Check size={17} /> : <Copy size={17} />}
      {(content || status) && <span role="status">{label}</span>}
    </button>
  );
}

function FilePane({ url, path, close }: { url: string; path: string; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [text, setText] = useState<string>();
  const [error, setError] = useState("");
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    const controller = new AbortController();
    const { signal } = controller;
    void fetch(url + "&file=" + encodeURIComponent(path), { signal, cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw Error(String(res.status));
        const data = await res.json();
        if (!signal.aborted) setText(data.text);
      })
      .catch((e) => {
        if (!signal.aborted)
          setError(
            e.message === "415" ? "Preview supports UTF-8 text files up to 2 MB." : "This file is no longer available.",
          );
      });
    return () => {
      controller.abort();
      el.close();
    };
  }, [url, path]);
  return (
    <dialog
      className="reply-pane"
      ref={dialog}
      aria-label="File preview"
      onCancel={close}
      onKeyDown={(e) => {
        if (e.key === "Escape") e.stopPropagation();
      }}
    >
      <header>
        <strong title={path}>{path.split("/").pop()}</strong>
        {text !== undefined && <CopyButton content text={text} />}
        <button type="button" aria-label="Close" title="Close" onClick={close}>
          <X size={19} />
        </button>
      </header>
      <div className="reply-body">
        {text === undefined ? (
          <p role="status">{error || "Loading file…"}</p>
        ) : /\.(md|markdown|mdown)$/i.test(path) ? (
          <ReplyMarkdown text={text} />
        ) : (
          <pre>{text}</pre>
        )}
      </div>
    </dialog>
  );
}

export function ReplyActions({ text, url }: { text?: string; url?: string }) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [files, setFiles] = useState<string[]>();
  const [error, setError] = useState(false);
  const [path, setPath] = useState("");
  useEffect(() => {
    if (!open || !url) return;
    const controller = new AbortController();
    const { signal } = controller;
    setFiles(undefined);
    setError(false);
    void fetch(url, { signal, cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw Error();
        const data = await res.json();
        if (!Array.isArray(data.files)) throw Error();
        if (!signal.aborted) setFiles(data.files);
      })
      .catch(() => {
        if (!signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, [open, url]);
  return (
    <div className="reply-actions">
      {text !== undefined && <CopyButton text={text} />}
      {url && (
        <>
          <button
            type="button"
            ref={trigger}
            aria-label="Files in this response"
            title="Files in this response"
            popoverTarget={id}
          >
            <Ellipsis size={19} />
          </button>
          <div
            id={id}
            popover="auto"
            className="reply-menu"
            onToggle={(e) => {
              const menu = e.currentTarget;
              const visible = menu.matches(":popover-open");
              setOpen(visible);
              if (!visible || !trigger.current) return;
              const rect = trigger.current.getBoundingClientRect();
              const above = rect.top > innerHeight / 2;
              menu.style.left = Math.max(8, Math.min(rect.left, innerWidth - menu.offsetWidth - 8)) + "px";
              menu.style.top = above ? "auto" : rect.bottom + 4 + "px";
              menu.style.bottom = above ? innerHeight - rect.top + 4 + "px" : "auto";
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") e.stopPropagation();
            }}
          >
            <strong>Files in this response</strong>
            {files?.length ? (
              files.map((file) => (
                <button
                  type="button"
                  key={file}
                  title={file}
                  onClick={(e) => {
                    e.currentTarget.closest<HTMLElement>("[popover]")?.hidePopover();
                    setPath(file);
                  }}
                >
                  <FileText size={16} />
                  <span>
                    {file.split("/").pop()}
                    <small>{file}</small>
                  </span>
                </button>
              ))
            ) : (
              <span role="status">
                {error ? "Couldn’t load files." : files ? "No workspace files found." : "Looking for files…"}
              </span>
            )}
          </div>
          {path && (
            <FilePane
              url={url}
              path={path}
              close={() => {
                setPath("");
                trigger.current?.focus();
              }}
            />
          )}
        </>
      )}
    </div>
  );
}
