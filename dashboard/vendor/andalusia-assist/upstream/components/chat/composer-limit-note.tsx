"use client";

import { useLanguage } from "@/hooks/use-language";
import { format } from "@/lib/i18n/dictionary";

import { useDailyUsage } from "@/components/usage/daily-usage";

export const LIMIT_WARN_PERCENT = 80;

export function useLimitReached(): boolean {
  const { percent } = useDailyUsage();
  return percent !== null && percent >= 100;
}

export function ComposerLimitNote() {
  const { t } = useLanguage();
  const { percent } = useDailyUsage();
  if (percent === null || percent < LIMIT_WARN_PERCENT) return null;
  const text =
    percent >= 100
      ? t.chat.composerLimitNote.reached
      : format(t.chat.composerLimitNote.used, { percent });
  return (
    <p role="status" className="mb-1.5 px-1 text-caption text-fg-muted">
      {text}
    </p>
  );
}
