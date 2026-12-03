"use client";

import { useLanguage } from "@/hooks/use-language";

import { useState } from "react";
import { useConversations } from "@/components/chat/chat-provider";
import { ChevronDown } from "@/components/icons";
import { Button } from "@/components/ui/button";

export const ACTION =
  "inline-flex size-7 items-center justify-center rounded-md text-fg-muted hover:bg-hover hover:text-fg dark:hover:bg-hover aria-expanded:bg-transparent disabled:opacity-40 disabled:hover:bg-transparent";
const MENU_ITEM =
  "flex w-full h-auto items-center justify-start rounded-md px-2 py-1.5 text-start text-ui font-normal text-fg hover:bg-hover dark:hover:bg-hover focus-visible:bg-hover";

/** Retry with another model, from the model list already in the page. */
export function ModelMenu({ disabled, onPick }: { disabled: boolean; onPick: (model: string) => void }) {
  const { t } = useLanguage();
  const { models } = useConversations();
  const [open, setOpen] = useState(false);
  if (models.length === 0) return null;
  return (
    <div
      className="relative"
      onKeyDown={(event) => event.key === "Escape" && setOpen(false)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <Button
        type="button"
        variant="ghost"
        size="icon"
        aria-label={t.chat.retryMenu.another}
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((value) => !value)}
        className={ACTION}
      >
        <ChevronDown size={16} />
      </Button>
      {open ? (
        <div role="menu" className="absolute start-0 top-full z-50 mt-1 min-w-48 rounded-xl border border-border bg-surface p-1.5 shadow-lg">
          {models.map((model) => (
            <Button
              key={model.id}
              type="button"
              variant="ghost"
              role="menuitem"
              className={MENU_ITEM}
              onClick={() => {
                setOpen(false);
                onPick(model.id);
              }}
            >
              {model.name}
            </Button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
