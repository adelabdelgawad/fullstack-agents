"use client";

import { useLanguage } from "@/hooks/use-language";

import { useId, useRef, useState, type KeyboardEvent } from "react";
import { listPrompts } from "@/app/(app)/settings/actions";
import { Button } from "@/components/ui/button";
import { matchPrompts } from "@/lib/chat/prompt-match";
import type { PromptDto } from "@/lib/types/api";

export function usePromptPicker(value: string, onChange: (value: string) => void) {
  const { t } = useLanguage();
  const id = useId();
  const requested = useRef(false);
  const [items, setItems] = useState<PromptDto[]>([]);
  const [opened, setOpened] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [index, setIndex] = useState(0);
  const matches = matchPrompts(items, value.slice(1));
  const open = opened && value.startsWith("/");
  const active = Math.min(index, Math.max(0, matches.length - 1));
  const change = (text: string) => {
    onChange(text);
    setOpened(text.startsWith("/"));
    setIndex(0);
    if (!text.startsWith("/") || requested.current) return;
    requested.current = true;
    setLoading(true);
    void listPrompts("").then((result) => {
      if (result.ok) setItems(result.items);
      else setError(result.message);
    }).catch(() => setError(t.chat.promptPicker.failed))
      .finally(() => setLoading(false));
  };
  const pick = (prompt: PromptDto) => {
    onChange(prompt.body);
    setOpened(false);
  };
  const keyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (!open || event.nativeEvent.isComposing) return false;
    if (event.key === "Escape") setOpened(false);
    else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      setIndex((active + (event.key === "ArrowDown" ? 1 : -1) + matches.length) % (matches.length || 1));
    } else if ((event.key === "Enter" && !event.shiftKey) || event.key === "Tab") {
      if (!matches[active]) { setOpened(false); return false; }
      pick(matches[active]);
    } else return false;
    event.preventDefault();
    return true;
  };
  return { id, open, matches, active, loading, error, change, pick, keyDown };
}

export function PromptPicker({ picker }: { picker: ReturnType<typeof usePromptPicker> }) {
  const { t } = useLanguage();
  if (!picker.open) return null;
  return (
    <div className="absolute bottom-full start-0 z-20 mb-2 w-full rounded-control border border-border bg-surface p-2 text-ui text-fg shadow-popover">
      <p role="status" className="px-2 py-1 text-fg-muted">
        {picker.loading ? t.chat.promptPicker.loading : picker.error ?? (picker.matches.length ? t.chat.promptPicker.saved : t.chat.promptPicker.none)}
      </p>
      <ul id={picker.id} role="listbox" aria-label={t.chat.promptPicker.saved} className="max-h-64 overflow-y-auto">
        {picker.matches.map((prompt, index) => (
          <li key={prompt.id} role="presentation">
            <Button id={`${picker.id}-${index}`} role="option" aria-selected={index === picker.active}
              tabIndex={-1} variant="ghost" onMouseDown={(event) => event.preventDefault()}
              ref={(element) => { if (index === picker.active) element?.scrollIntoView({ block: "nearest" }); }}
              onClick={() => picker.pick(prompt)}
              className={`h-auto w-full justify-start whitespace-normal text-start ${index === picker.active ? "bg-hover" : ""}`}>
              <span>{prompt.title}{!prompt.mine && <span className="ms-2 text-caption text-fg-muted">{prompt.ownerName}</span>}</span>
            </Button>
          </li>
        ))}
      </ul>
    </div>
  );
}
