"use client";

import { useLanguage } from "@/hooks/use-language";
import { format } from "@/lib/i18n/dictionary";
import { useState, useTransition } from "react";
import { TriangleAlert } from "lucide-react";
import { setConnectorActive, startConnect } from "@/app/(app)/settings/actions";
import { ITEM, POPUP } from "@/components/chat/menu";
import { Switch } from "@/components/ui/switch";
import type { UserConnectorDto } from "@/lib/types/api";

const isOn = (connector: UserConnectorDto) =>
  connector.connected && connector.status === "connected" && connector.active;

export function ConnectorsFlyout({ connectors, onChange }: {
  connectors: UserConnectorDto[];
  onChange: (connector: UserConnectorDto) => void;
}) {
  const { t } = useLanguage();
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const connected = connectors.filter((c) => c.connected);

  const setActive = (connector: UserConnectorDto, active: boolean) => {
    onChange({ ...connector, active });
    startTransition(async () => {
      try {
        const result = await setConnectorActive(connector.id, active);
        if (result.ok) onChange(result.connector);
        else { onChange(connector); setError(result.message); }
      } catch {
        onChange(connector);
        setError(t.chat.connectorsFlyout.updateFailed);
      }
    });
  };

  const connect = (connector: UserConnectorDto) => {
    startTransition(async () => {
      try {
        const result = await startConnect(connector.id);
        if (result.ok) window.location.assign(result.authorizeUrl);
        else setError(result.message);
      } catch {
        setError(t.chat.connectorsFlyout.connectFailed);
      }
    });
  };

  const toggle = (connector: UserConnectorDto, on: boolean) => {
    setError(null);
    if (on && !(connector.connected && connector.status === "connected")) connect(connector);
    else setActive(connector, on);
  };

  return (
    <div role="menu" aria-label={t.chat.connectorsFlyout.connectors} className={`${POPUP} bottom-0 start-full ms-1 max-h-80 w-72 overflow-y-auto`}>
      {connected.length === 0 ? <p className="px-2 py-1.5 text-ui text-fg-muted">{t.chat.connectorsFlyout.none}</p> : null}
      {connected.map((connector) => (
        <div key={connector.id} className={ITEM}>
          <span className="truncate">{connector.name}</span>
          {connector.status === "needs_reconnect" ? (
            <TriangleAlert size={16} className="shrink-0 text-danger" aria-label={t.chat.connectorsFlyout.reconnect} />
          ) : null}
          <Switch
            role="menuitemcheckbox"
            aria-checked={isOn(connector)}
            aria-label={format(t.chat.connectorsFlyout.use, { name: connector.name })}
            className="ms-auto"
            checked={isOn(connector)}
            disabled={pending}
            onCheckedChange={(on) => toggle(connector, on)}
          />
        </div>
      ))}
      {error ? <p role="alert" className="px-2 py-1.5 text-caption text-danger">{error}</p> : null}
    </div>
  );
}
