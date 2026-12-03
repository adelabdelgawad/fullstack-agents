"use client";

import { format } from "@/lib/i18n/dictionary";

import { useLanguage } from "@/hooks/use-language";

import { createContext, useContext, useMemo, useState } from "react";

interface DailyUsageValue {
  percent: number | null;
  setPercent: (percent: number) => void;
}

const DailyUsageContext = createContext<DailyUsageValue | null>(null);

export function DailyUsageProvider({
  initialPercent,
  children,
}: {
  initialPercent: number | null;
  children: React.ReactNode;
}) {
  const [percent, setPercent] = useState(initialPercent);
  const value = useMemo(() => ({ percent, setPercent }), [percent]);
  return <DailyUsageContext value={value}>{children}</DailyUsageContext>;
}

export function useDailyUsage(): DailyUsageValue {
  const value = useContext(DailyUsageContext);
  if (!value) throw new Error("useDailyUsage needs DailyUsageProvider");
  return value;
}

export function usageRingClass(percent: number): string {
  const ring = "md:ring-2 md:ring-offset-2 md:ring-offset-sidebar";
  if (percent >= 100) return `${ring} md:ring-danger`;
  if (percent >= 80) return `${ring} md:ring-accent`;
  return `${ring} md:ring-fg-muted`;
}

function fillClass(percent: number): string {
  if (percent >= 100) return "bg-danger";
  if (percent >= 80) return "bg-accent";
  return "bg-fg-muted";
}

export function DailyUsageBar({ compact }: { compact: boolean }) {
  const { t } = useLanguage();
  const { percent } = useDailyUsage();
  if (percent === null) return null;
  return (
    <div className={`shrink-0 px-4 pb-1 ${compact ? "md:hidden" : ""}`}>
      <p className="mb-1 text-caption text-fg-muted">{format(t.admin.usageDailyUsage.percent, { percent })}</p>
      <div
        role="progressbar"
        aria-label={t.admin.usageDailyUsage.dailyUsage}
        aria-valuenow={percent}
        aria-valuemin={0}
        aria-valuemax={100}
        className="h-1 overflow-hidden rounded-full bg-bg-400"
      >
        <div className={`h-full ${fillClass(percent)}`} style={{ width: `${percent}%` }} />
      </div>
    </div>
  );
}
