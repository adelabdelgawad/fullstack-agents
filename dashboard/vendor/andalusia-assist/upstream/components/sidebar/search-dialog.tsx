"use client";

import { format } from "@/lib/i18n/dictionary";
import { useLanguage } from "@/hooks/use-language";
import { useRouter } from "next/navigation";
import { useEffect, useId, useMemo, useState } from "react";
import { useConversations } from "@/components/chat/chat-provider";
import { Plus } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { chatTitle } from "@/lib/chat/sidebar";
import { highlight, relativeAge } from "@/lib/chat/search";
import type { SearchHit, SearchResponse } from "@/lib/types/search";

const DEBOUNCE_MS = 250;
const RECENTS = 8;

type Outcome = { query: string; hits: SearchHit[] } | { query: string; error: true };

interface Row {
  id: string;
  title: string;
  snippet?: string | null;
  age?: string;
  action?: "new-chat";
  chatId?: string;
}

interface Section {
  id: string;
  label: string;
  rows: Row[];
}

async function search(query: string, signal: AbortSignal): Promise<Outcome> {
  try {
    const response = await fetch(`/backend/chat/search?q=${encodeURIComponent(query)}`, {
      headers: { accept: "application/json" },
      signal,
    });
    if (!response.ok) return { query, error: true };
    const body = (await response.json()) as SearchResponse;
    return { query, hits: body.items };
  } catch {
    return { query, error: true };
  }
}

function Marked({ text, query }: { text: string; query: string }) {
  return highlight(text, query).map((part, i) =>
    part.match ? (
      <mark key={i} className="bg-transparent font-semibold text-fg">
        {part.text}
      </mark>
    ) : (
      <span key={i}>{part.text}</span>
    ),
  );
}

function ChatIcon() {
  return (
    <svg viewBox="0 0 24 24" width={18} height={18} fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0 text-fg-muted">
      <path d="M21 12a8 8 0 0 1-11.6 7.1L4 20.5l1.4-4.6A8 8 0 1 1 21 12Z" />
    </svg>
  );
}

function Key({ children }: { children: string }) {
  return <kbd className="rounded border border-border px-1.5 font-sans text-caption text-fg-muted">{children}</kbd>;
}

function ResultRow({ row, query, id, active, onHover, onOpen }: {
  row: Row;
  query: string;
  id: string;
  active: boolean;
  onHover: () => void;
  onOpen: () => void;
}) {
  return (
    <li
      id={id}
      role="option"
      aria-selected={active}
      onMouseMove={onHover}
      onClick={onOpen}
     className={`flex h-9 cursor-pointer items-center gap-3 rounded-lg px-3 text-ui ${active ? "bg-hover" : ""}`}
    >
      {row.action ? <Plus size={18} className="shrink-0 text-fg-muted" /> : <ChatIcon />}
      <span className="flex min-w-0 flex-1 items-baseline gap-2">
        <span className="shrink-0 max-w-[60%] truncate">
          <Marked text={row.title} query={query} />
        </span>
        {row.snippet ? (
          <span className="min-w-0 truncate text-fg-muted">
            “<Marked text={row.snippet} query={query} />”
          </span>
        ) : null}
      </span>
      {row.age ? <span className="shrink-0 text-caption text-fg-muted">{row.age}</span> : null}
      {active ? <span aria-hidden="true" className="shrink-0 text-caption text-fg-muted">↵</span> : null}
    </li>
  );
}

function useSearch(query: string) {
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  useEffect(() => {
    if (query === "") return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      void search(query, controller.signal).then((next) => {
        if (!controller.signal.aborted) setOutcome(next);
      });
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query]);
  return outcome && outcome.query === query ? outcome : null;
}

export function SearchDialog({ onClose }: { onClose: () => void }) {
  const { t } = useLanguage();
  const router = useRouter();
  const { conversations } = useConversations();
  const uid = useId();
  const [text, setText] = useState("");
  const [selected, setSelected] = useState(0);
  const query = text.trim();
  const current = useSearch(query);

  const sections = useMemo<Section[]>(() => {
    if (query === "") {
      const recents = [...conversations]
        .sort((a, b) => Date.parse(b.updatedAt) - Date.parse(a.updatedAt))
        .slice(0, RECENTS)
        .map((c): Row => ({ id: c.id, chatId: c.id, title: chatTitle(c, t.shell.sidebar) }));
      return [
        { id: "recents", label: t.shell.searchDialog.recents, rows: recents },
        { id: "actions", label: t.shell.searchDialog.actions, rows: [{ id: "new-chat", title: t.shell.searchDialog.newChat, action: "new-chat" as const }] },
      ].filter((section) => section.rows.length > 0);
    }
    if (!current || "error" in current) return [];
    const now = new Date();
    const rows = current.hits.map(
      ({ conversation, snippet }): Row => ({
        id: conversation.id,
        chatId: conversation.id,
        title: chatTitle(conversation, t.shell.sidebar),
        snippet,
        age: relativeAge(conversation.updatedAt, now, t.shell.search),
      }),
    );
    return rows.length > 0 ? [{ id: "results", label: t.shell.searchDialog.chats, rows }] : [];
  }, [query, conversations, current, t]);

  const rows = sections.flatMap((section) => section.rows);
  const index = Math.min(selected, Math.max(rows.length - 1, 0));
  const optionId = (position: number) => `${uid}-opt-${position}`;

  useEffect(() => {
    document.getElementById(`${uid}-opt-${index}`)?.scrollIntoView({ block: "nearest" });
  }, [uid, index]);

  const open = (row: Row) => {
    router.push(row.chatId ? `/chat/${row.chatId}` : "/");
    onClose();
  };

  const onKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (rows.length === 0) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setSelected((index + 1) % rows.length);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setSelected((index - 1 + rows.length) % rows.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      const row = rows[index];
      if (row) open(row);
    }
  };

  let status: string | null = null;
  if (query !== "") {
    if (current === null) status = t.shell.searchDialog.searching;
    else if ("error" in current) status = t.shell.searchDialog.searchFailedTryAgain;
    else if (rows.length === 0) status = format(t.shell.searchDialog.noChatsMatchQuery, { query });
  }

  let offset = 0;
  return (
    <Dialog
      open
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      <DialogContent
        aria-label={t.shell.searchDialog.search}
        showCloseButton={false}
       className="top-[12vh] w-[min(720px,calc(100vw-32px))] translate-y-0 gap-0 overflow-hidden rounded-2xl border border-border bg-surface p-0 text-fg shadow-popover ring-0 sm:max-w-none max-w-none"
      >
        <div className="flex items-center gap-2 px-4">
          <Input
            autoFocus
            role="combobox"
            aria-expanded={rows.length > 0}
            aria-controls={`${uid}-list`}
            aria-activedescendant={rows.length > 0 ? optionId(index) : undefined}
            aria-label={t.shell.searchDialog.search}
            maxLength={100}
            value={text}
            placeholder={t.shell.searchDialog.search}
            onChange={(event) => {
              setText(event.target.value);
              setSelected(0);
            }}
            onKeyDown={onKeyDown}
           className="h-14 min-w-0 flex-1 border-0 bg-transparent px-0 py-0 text-[18px] text-fg outline-none placeholder:text-fg-muted focus-visible:shadow-none focus-visible:outline-none md:text-[18px] dark:bg-transparent"
          />
          <DialogClose
            aria-label={t.shell.searchDialog.closeSearch}
            render={<Button variant="ghost" size="icon" className="rounded-lg text-fg-muted hover:bg-hover" />}
          >
            <svg viewBox="0 0 24 24" width={18} height={18} fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinecap="round" aria-hidden="true">
              <path d="M6 6l12 12M18 6 6 18" />
            </svg>
          </DialogClose>
        </div>
        <div className="max-h-[60vh] overflow-y-auto border-t border-border p-2">
          {status ? (
            <p role="status" className="px-3 py-2 text-ui text-fg-muted">
              {status}
            </p>
          ) : null}
          <div id={`${uid}-list`} role="listbox" aria-label={t.shell.searchDialog.results}>
            {sections.map((section) => {
              const start = offset;
              offset += section.rows.length;
              return (
                <div key={section.id} role="group" aria-labelledby={`${uid}-${section.id}`}>
                  <div id={`${uid}-${section.id}`} className="px-3 pb-1 pt-2 text-caption text-fg-muted">
                    {section.label}
                  </div>
                  <ul role="presentation">
                    {section.rows.map((row, i) => (
                      <ResultRow
                        key={row.id}
                        row={row}
                        query={query}
                        id={optionId(start + i)}
                        active={start + i === index}
                        onHover={() => setSelected(start + i)}
                        onOpen={() => open(row)}
                      />
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
        </div>
        <div className="flex items-center gap-4 border-t border-border px-4 py-2.5 text-caption text-fg-muted">
          <span className="flex items-center gap-1.5">{t.common.actions.close}<Key>Esc</Key></span>
          <span className="flex items-center gap-1.5">{t.shell.searchDialog.navigate}<Key>↑</Key><Key>↓</Key></span>
          <span className="flex items-center gap-1.5">{t.shell.searchDialog.open}<Key>↵</Key></span>
        </div>
      </DialogContent>
    </Dialog>
  );
}
