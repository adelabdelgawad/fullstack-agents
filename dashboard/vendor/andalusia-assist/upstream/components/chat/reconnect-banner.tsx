"use client";

import { useLanguage } from "@/hooks/use-language";
import { format } from "@/lib/i18n/dictionary";
import { useState } from "react";
import { startConnect } from "@/app/(app)/settings/actions";
import { Close } from "@/components/icons";
import { Button } from "@/components/ui/button";

export interface ReconnectConnection {
  connectorId: string;
  connectorName: string;
}

export function ReconnectBanner({ connection, onDismiss }: {
  connection: ReconnectConnection;
  onDismiss(): void;
}) {
  const { t } = useLanguage();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function reconnect() {
    setPending(true);
    setError(null);
    try {
      const result = await startConnect(connection.connectorId);
      if (result.ok) window.location.assign(result.authorizeUrl);
      else setError(result.message);
    } catch {
      setError(t.chat.reconnectBanner.failed);
    } finally {
      setPending(false);
    }
  }

  return (
    <div role="status" className="mb-3 flex items-center gap-3 rounded-lg bg-hover p-3 text-caption text-fg">
      <svg viewBox="0 0 20 20" width="20" height="20" fill="none" className="shrink-0 text-fg-muted" aria-hidden="true">
        <path d="M10 2 19 18H1L10 2Z" stroke="currentColor" strokeLinejoin="round" />
        <path d="M10 7v5m0 2v1" stroke="currentColor" strokeLinecap="round" />
      </svg>
      <div className="min-w-0 flex-1">
        <p>{format(t.chat.reconnectBanner.stopped, { name: connection.connectorName })}</p>
        {error ? <p className="mt-1 text-danger">{error}</p> : null}
      </div>
      <Button type="button" variant="outline" size="sm" disabled={pending} onClick={() => { void reconnect(); }}>
        {pending ? t.chat.reconnectBanner.connecting : t.chat.reconnectBanner.reconnect}
      </Button>
      <Button type="button" variant="ghost" size="icon-xs" aria-label={t.chat.reconnectBanner.dismiss} onClick={onDismiss}>
        <Close size={14} />
      </Button>
    </div>
  );
}
