import type { ReactNode } from "react";

export function DailyUsageBar(_props: { compact: boolean }) { return null; }
export function useDailyUsage() { return { percent: null, setPercent: (_percent: number) => {} }; }
export function DailyUsageProvider({ children }: { initialPercent: number | null; children: ReactNode }) { return <>{children}</>; }
export function usageRingClass(_percent: number) { return ""; }
