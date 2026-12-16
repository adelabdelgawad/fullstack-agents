// Fork of Paperclip Office AgentMonitor.tsx, upstream 9ef9f29.
// Adds per-agent dashboard Information/Console/Chat/Herdr tabs and a shell that pauses the floor. In the Office view
// the shell docks into the pane right of the running sessions (officeSlots), so the top bar and roster stay in view;
// its fullscreen button puts the whole Office, roster included, on the screen.
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useOfficeSlots } from "./officeSlots";
import { usePluginData, useHostNavigation } from "../../../vendor/paperclip-office/sdk";
import { useAgentTabs } from "./AgentTabs";
import { useStore } from "../../../vendor/paperclip-office/src/adapters/store.js";
import type { OfficeState } from "../../../vendor/paperclip-office/src/shared/office.js";
import { formatSpend } from "../../../vendor/paperclip-office/src/shared/cost.js";
import type { AgentDetail } from "../../../vendor/paperclip-office/src/worker/agent-detail.js";

const POLL_MS = 4000;

const LED_COLOR: Record<OfficeState | "stuck", string> = {
  working: "oklch(72% 0.15 75)",
  thinking: "oklch(62% 0.12 220)",
  blocked: "oklch(62% 0.17 25)",
  idle: "oklch(55% 0 0)",
  stuck: "oklch(58% 0.22 25)",
};

const TABS = ["Information", "Console", "Chat", "Herdr", "Status", "Issues", "Runs", "Tasks"] as const;
type Tab = (typeof TABS)[number];
export function ago(iso: string | null): string {
  if (!iso) return "";
  const min = Math.max(0, Math.floor((Date.now() - Date.parse(iso)) / 60_000));
  if (min < 1) return "just now";
  if (min < 60) return `${min}m`;
  return `${Math.floor(min / 60)}h ${min % 60}m`;
}

export function snippet(text: string | null, chars: number): string {
  if (!text) return "";
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length > chars ? `${flat.slice(0, chars)}…` : flat;
}

function IssueLine({ issue }: { issue: { id: string; identifier: string | null; title: string; status: string } }) {
  const nav = useHostNavigation();
  return (
    <a {...nav.linkProps(`/issues/${issue.identifier ?? issue.id}`)} className="am-issue">
      {issue.identifier ?? issue.id.slice(0, 8)} <span className="am-issue-title">{issue.title}</span>
    </a>
  );
}

function StatusTab({ data }: { data: AgentDetail }) {
  const { office, manager, runs } = data;
  return (
    <div>
      {office.progress !== null && (
        <div className="am-block">
          <div className="am-progress-track">
            <div className="am-progress-fill" style={{ width: `${Math.round(office.progress * 100)}%` }} />
          </div>
          <div className="am-dim">{Math.round(office.progress * 100)}% of subtasks done</div>
        </div>
      )}
      <div className="am-label">
        {office.stuck
          ? `Stuck: ${office.stuckReason}`
          : `${office.state}${office.since ? ` · ${ago(office.since)}` : ""}`}
      </div>
      {data.cost && (
        <div className="am-dim" style={{ marginBottom: 8 }}>
          {formatSpend(office.costTodayCents, office.tokensToday, data.cost)} today ·{" "}
          {formatSpend(office.costCents, office.tokens, data.cost)} this window
          {office.overBudget && <span style={{ color: "oklch(72% 0.19 30)" }}> · over budget</span>}
        </div>
      )}
      {office.issue ? (
        <IssueLine
          issue={{
            id: office.issue.id,
            identifier: office.issue.label,
            title: office.issue.title,
            status: office.issue.status,
          }}
        />
      ) : (
        <span className="am-dim">no current issue</span>
      )}
      <div className="am-label" style={{ marginTop: 14 }}>
        Reports to {manager ? <span className="am-strong">{manager.name}</span> : "no one"}
      </div>
      {runs[0]?.stdoutExcerpt && (
        <>
          <div className="am-label" style={{ marginTop: 14 }}>
            Latest output
          </div>
          <div className="am-dim">{snippet(runs[0].stdoutExcerpt, 160)}</div>
        </>
      )}
    </div>
  );
}

function useClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);
  return now;
}

function MonitorScreen({ companyId, agentId, onClose }: { companyId: string; agentId: string; onClose: () => void }) {
  const { data, refresh } = usePluginData<AgentDetail>("agent", { companyId, agentId });
  const [tab, setTab] = useState<Tab>("Information");
  const clock = useClock();

  useEffect(() => {
    useStore.setState({ fullscreenAgentId: agentId });
    return () => useStore.setState({ fullscreenAgentId: null });
  }, [agentId]);

  useEffect(() => {
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  if (!data) return <div className="am-connecting">connecting...</div>;

  return <MonitorDesktop data={data} tab={tab} setTab={setTab} clock={clock} agentId={agentId} onClose={onClose} />;
}

function MonitorDesktop({
  data,
  tab,
  setTab,
  clock,
  agentId,
  onClose,
}: {
  data: AgentDetail;
  tab: Tab;
  setTab(tab: Tab): void;
  clock: Date;
  agentId: string;
  onClose(): void;
}) {
  const { render, tabsFor } = useAgentTabs();
  const { agent, office } = data;
  const led = office.stuck ? LED_COLOR.stuck : LED_COLOR[office.state];

  return (
    <div className="am-desktop">
      <div className="am-topbar">
        <span className="am-led" style={{ background: led }} aria-hidden="true" />
        <span className="am-topbar-name">{agent.name}</span>
        <span className="am-badge">{office.levelName}</span>
        <span className="am-topbar-spacer" />
        <span className="am-clock">{clock.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
        <FullscreenButton />
        <button
          type="button"
          className="am-icon am-window-close"
          onClick={onClose}
          aria-label="Close monitor"
          title="Close"
        >
          ✕
        </button>
      </div>
      <div className="am-body">
        <div className="am-window">
          <div className="am-window-titlebar">
            <select aria-label="Agent view" value={tab} onChange={(event) => setTab(event.currentTarget.value as Tab)}>
              {(tabsFor ? tabsFor(agentId) : TABS).map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </div>
          <div className={`am-window-body${tab !== "Status" ? " am-dashboard" : ""}`}>
            {tab !== "Status" && render(tab, agentId, onClose)}
            <UpstreamTab tab={tab} data={data} />
          </div>
        </div>
      </div>
    </div>
  );
}

function UpstreamTab({ tab, data }: { tab: Tab; data: AgentDetail }) {
  return <>{tab === "Status" && <StatusTab data={data} />}</>;
}

/** The browser's fullscreen state, followed as it changes (the button, Escape, F11). */
function useFullscreenElement(): Element | null {
  const [element, setElement] = useState<Element | null>(() => document.fullscreenElement);
  useEffect(() => {
    const changed = () => setElement(document.fullscreenElement);
    document.addEventListener("fullscreenchange", changed);
    return () => document.removeEventListener("fullscreenchange", changed);
  }, []);
  return element;
}

/** Puts the whole Office (running sessions, this window and its sidebar) in browser fullscreen, or the window alone
 * where there is no Office around it; or takes it out. */
function FullscreenButton() {
  const ref = useRef<HTMLButtonElement>(null);
  const full = useFullscreenElement();
  const own = Boolean(full && ref.current && full.contains(ref.current));
  const toggle = () => {
    if (own) void document.exitFullscreen();
    else
      void (
        ref.current?.closest<HTMLElement>(".office-view") ?? ref.current?.closest<HTMLElement>(".am-backdrop")
      )?.requestFullscreen?.();
  };
  return (
    <button
      ref={ref}
      type="button"
      className="am-icon am-fullscreen"
      aria-pressed={own}
      aria-label={own ? "Exit fullscreen" : "Fullscreen"}
      title={own ? "Exit fullscreen" : "Fullscreen"}
      onClick={toggle}
    >
      {own ? "⤡" : "⛶"}
    </button>
  );
}

export function AgentMonitor({ companyId }: { companyId: string }) {
  const selectedId = useStore((s) => s.selectedId);
  const close = () => useStore.setState({ selectedId: null });

  useEffect(() => {
    if (!selectedId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectedId]);

  if (!selectedId) return null;

  return <MonitorShell renderedId={selectedId} companyId={companyId} close={close} />;
}

function MonitorShell({ renderedId, companyId, close }: { renderedId: string; companyId: string; close(): void }) {
  const { pane } = useOfficeSlots();
  const full = useFullscreenElement();
  // While something without the pane is fullscreen (the floor itself), only what is inside it shows: stay there.
  const docked = pane && (!full || full.contains(pane));
  const shell = (
    <div className={`am-backdrop${docked ? " am-docked" : ""}`} onClick={close}>
      <style>{AM_CSS}</style>
      <div className="am-shell" onClick={(e) => e.stopPropagation()}>
        <MonitorScreen key={renderedId} companyId={companyId} agentId={renderedId} onClose={close} />
      </div>
    </div>
  );
  return docked ? createPortal(shell, pane) : shell;
}

const AM_CSS = `
.am-backdrop { position: fixed; inset: 0; background: rgba(0,0,0,0.7); display: flex; align-items: center; justify-content: center; z-index: 1000; padding: 0; }
.am-shell { display: flex; flex-direction: column; align-items: center; width: 100vw; height: 100vh; font-family: var(--font-mono, monospace); }
.am-backdrop.am-docked { position: absolute; z-index: 50; }
.am-backdrop.am-docked .am-shell { width: 100%; height: 100%; }
.am-backdrop:fullscreen .am-shell { width: 100vw; height: 100vh; }
.am-icon { background: none; border: none; color: #9df0b0; cursor: pointer; font-family: inherit; font-size: 15px; line-height: 1; padding: 2px 4px; }
.am-icon:hover, .am-icon:focus-visible { color: #eafff0; }
.am-window-titlebar select { background: var(--panel); color: var(--ink); border: 1px solid var(--line); border-radius: 6px; padding: 5px 10px; font: 14px system-ui; }
.am-desktop { position: absolute; inset: 0; display: flex; flex-direction: column; background: #03170c; color: #c9ffd6; font-size: 12px; }
.am-topbar { display: flex; align-items: center; gap: 8px; padding: 6px 10px; background: #051f10; border-bottom: 1px solid #1f4a2c; flex: none; }
.am-led { width: 8px; height: 8px; border-radius: 50%; flex: none; }
.am-topbar-name { color: #eafff0; font-weight: 600; }
.am-badge { font-size: 10px; padding: 1px 6px; border: 1px solid #1f4a2c; color: #9df0b0; }
.am-topbar-spacer { flex: 1; }
.am-clock { color: #5fdc7a99; }
.am-body { flex: 1; display: flex; min-height: 0; }
.am-window { flex: 1; display: flex; flex-direction: column; min-width: 0; }
.am-window-titlebar { display: flex; align-items: center; gap: 8px; padding: 5px 8px; background: #0a2a16; border-bottom: 1px solid #1f4a2c; flex: none; }
.am-window-body { flex: 1; overflow-y: auto; padding: 12px; scrollbar-width: thin; scrollbar-color: #1f4a2c #02130a; }
.am-window-body::-webkit-scrollbar { width: 8px; }
.am-window-body::-webkit-scrollbar-track { background: #02130a; }
.am-window-body::-webkit-scrollbar-thumb { background: #1f4a2c; border: 1px solid #02130a; }
.am-label { font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; color: #5fdc7a; opacity: 0.7; margin-bottom: 6px; }
.am-dim { color: #5fdc7a99; }
.am-strong { color: #c9ffd6; }
.am-block { margin-bottom: 14px; }
.am-progress-track { width: 100%; height: 5px; background: #1f4a2c; overflow: hidden; }
.am-progress-fill { height: 100%; background: #5fdc7a; }
.am-issue { display: block; color: #9df0b0; text-decoration: none; font-size: 13px; padding: 3px 0; }
.am-issue-title { color: #5fdc7a99; }
.am-run { border-top: 1px solid #1f4a2c; padding: 6px 0; }
.am-run-head { display: flex; justify-content: space-between; color: #9df0b0; }
.am-error { color: oklch(72% 0.19 30); font-size: 12px; }
.am-terminal { white-space: pre-wrap; word-break: break-word; background: #02130a; border: 1px solid #1f4a2c; padding: 10px; font-size: 12px; color: #9df0b0; margin: 0; }
.am-neck, .am-base { display: none; }
.am-dashboard { background: var(--bg); color: var(--ink); font-family: var(--font-sans, sans-serif); }
@media (max-width: 480px) {
  .am-body { flex-direction: column; }
}
`;
