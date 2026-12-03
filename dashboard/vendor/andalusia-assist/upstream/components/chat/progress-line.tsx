"use client";

import { useLanguage } from "@/hooks/use-language";
import { format } from "@/lib/i18n/dictionary";
import { useEffect, useState } from "react";
import { elapsed, progressLabel, type LiveTurn } from "@/lib/chat/turns";

function Dots() {
  return (
    <span aria-hidden="true" className="flex items-center gap-1">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          style={{ animationDelay: `${i * 200}ms` }}
          className="size-1.5 animate-pulse rounded-full bg-accent motion-reduce:animate-none"
        />
      ))}
    </span>
  );
}

function Timer({ since }: { since: number }) {
  const { t } = useLanguage();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  return <span>{elapsed(now - since, t.chat.turns)}</span>;
}

export function ProgressLine({ turn }: { turn: LiveTurn }) {
  const { t } = useLanguage();
  const [mounted] = useState(() => Date.now());
  const label = progressLabel(turn, t.chat.turns);
  const steps = turn.steps ?? 0;
  if (label === null) {
    return (
      <span
        aria-hidden="true"
        className="ms-0.5 inline-block h-4 w-1.5 animate-pulse rounded-sm bg-accent align-middle"
      />
    );
  }
  return (
    <div role="status" className="flex items-center gap-2 text-ui text-fg-muted">
      <Dots />
      <span aria-live="polite" className="min-w-0">{label}</span>
      <span aria-hidden="true" className="shrink-0 whitespace-nowrap">
        {steps > 0 ? format(steps === 1 ? t.chat.progressLine.stepsOne : t.chat.progressLine.stepsOther, { count: steps }) : ""}·{" "}
        <Timer since={turn.startedAt ?? mounted} />
      </span>
    </div>
  );
}
