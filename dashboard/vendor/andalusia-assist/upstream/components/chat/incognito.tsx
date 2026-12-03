"use client";

import { useLanguage } from "@/hooks/use-language";
import { Ghost } from "@/components/icons";
import { Button } from "@/components/ui/button";

export function IncognitoToggle({ on, onChange, disabled }: {
  on: boolean;
  onChange: (on: boolean) => void;
  disabled?: boolean;
}) {
  const { t } = useLanguage();
  const label = on ? t.chat.incognito.leave : t.chat.incognito.chat;
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon-lg"
      aria-pressed={on}
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={() => onChange(!on)}
      className="absolute end-4 top-4 inline-flex size-9 items-center justify-center rounded-lg text-fg-muted hover:bg-hover hover:text-fg dark:hover:bg-hover aria-pressed:bg-bg-300 aria-pressed:text-fg disabled:opacity-40 md:end-8 [&_svg:not([class*='size-'])]:size-5"
    >
      <Ghost size={20} />
    </Button>
  );
}

export function IncognitoGreeting() {
  const { t } = useLanguage();
  return (
    <div className="max-w-chat text-center">
      <h1 className="font-serif text-[40px] font-light text-fg">{t.chat.incognito.greeting}</h1>
      <p className="mt-3 text-ui text-fg-muted">
        {t.chat.incognito.description}
      </p>
    </div>
  );
}

export function IncognitoNote() {
  const { t } = useLanguage();
  return (
    <p className="mb-2 text-center text-xs text-fg-muted">
      {t.chat.incognito.note}
    </p>
  );
}
