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
const POWER_OFF_MS = 220;

const LED_COLOR: Record<OfficeState | "stuck", string> = {
  working: "oklch(72% 0.15 75)",
  thinking: "oklch(62% 0.12 220)",
  blocked: "oklch(62% 0.17 25)",
  idle: "oklch(55% 0 0)",
  stuck: "oklch(58% 0.22 25)",
};

const TABS = ["Information", "Console", "Chat", "Herdr", "Status", "Issues", "Runs", "Tasks"] as const;
type Tab = (typeof TABS)[number];
const TAB_ICON: Record<Tab, string> = {
  Information: "ⓘ",
  Console: "⌨",
  Chat: "✉",
  Herdr: "▦",
  Status: "▣",
  Issues: "≡",
  Runs: "▶",
  Tasks: "☑",
};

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
        <span className="am-led" style={{ background: led, boxShadow: `0 0 6px 1px ${led}` }} aria-hidden="true" />
        <span className="am-topbar-name">{agent.name}</span>
        <span className="am-badge">{office.levelName}</span>
        <span className="am-topbar-spacer" />
        <span className="am-clock">{clock.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
        <FullscreenButton />
        <button type="button" className="am-icon am-window-close" onClick={onClose} aria-label="Close monitor" title="Close">
          ✕
        </button>
      </div>
      <div className="am-body">
        <div className="am-dock" role="tablist" aria-label="Agent views">
          {(tabsFor ? tabsFor(agentId) : TABS).map((t) => (
            <button
              key={t}
              role="tab"
              aria-selected={tab === t}
              className={`am-dock-item${tab === t ? " is-active" : ""}`}
              onClick={() => setTab(t)}
            >
              <span className="am-dock-icon" aria-hidden="true">
                {TAB_ICON[t]}
              </span>
              <span className="am-dock-label">{t}</span>
            </button>
          ))}
        </div>
        <div className="am-window">
          <div className="am-window-titlebar">
            <span className="am-dots" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
            <span className="am-window-title">{tab}</span>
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
  return (
    <>
      {tab === "Status" && <StatusTab data={data} />}
    </>
  );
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
    else void (ref.current?.closest<HTMLElement>(".office-view") ?? ref.current?.closest<HTMLElement>(".am-backdrop"))
      ?.requestFullscreen?.();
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

/** Styled as a pixel-art desk monitor: charcoal bezel with a thick chin, neck, base and a CRT power animation. */
export function AgentMonitor({ companyId }: { companyId: string }) {
  const selectedId = useStore((s) => s.selectedId);
  const [renderedId, setRenderedId] = useState<string | null>(null);
  const [poweredOn, setPoweredOn] = useState(false);

  useEffect(() => {
    if (selectedId) {
      setRenderedId(selectedId);
      const raf = requestAnimationFrame(() => setPoweredOn(true));
      return () => cancelAnimationFrame(raf);
    }
    return undefined;
  }, [selectedId]);

  const close = () => {
    setPoweredOn(false);
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    setTimeout(
      () => {
        useStore.setState({ selectedId: null });
        setRenderedId(null);
      },
      reduced ? 0 : POWER_OFF_MS,
    );
  };

  useEffect(() => {
    if (!selectedId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectedId]);

  if (!renderedId) return null;

  return <MonitorShell renderedId={renderedId} poweredOn={poweredOn} companyId={companyId} close={close} />;
}

function MonitorShell({
  renderedId,
  poweredOn,
  companyId,
  close,
}: {
  renderedId: string;
  poweredOn: boolean;
  companyId: string;
  close(): void;
}) {
  const { pane } = useOfficeSlots();
  const full = useFullscreenElement();
  // While something without the pane is fullscreen (the floor itself), only what is inside it shows: stay there.
  const docked = pane && (!full || full.contains(pane));
  const shell = (
    <div className={`am-backdrop${docked ? " am-docked" : ""}`} onClick={close}>
      <style>{AM_CSS}</style>
      <div className="am-shell" onClick={(e) => e.stopPropagation()}>
        <div className="am-bezel">
          <div className="am-screen-area">
            <div className={`am-crt${poweredOn ? " is-on" : ""}`}>
              <div className="am-scanlines" aria-hidden="true" />
              <div className="am-vignette" aria-hidden="true" />
              <MonitorScreen key={renderedId} companyId={companyId} agentId={renderedId} onClose={close} />
            </div>
          </div>
          <div className="am-chin">
            <span className="am-chin-led" aria-hidden="true" />
            <span className="am-chin-brand">paperclip</span>
          </div>
        </div>
        <div className="am-neck" />
        <div className="am-base" />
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
.am-bezel { display: flex; flex-direction: column; flex: 1; min-height: 0; box-sizing: border-box; width: 100%; background: #2b2d31; border: 3px solid #17181a; box-shadow: 4px 4px 0 #17181a, inset 0 0 0 2px #3c3f45; padding: 14px 14px 0; }
.am-screen-area { position: relative; width: 100%; flex: 1; min-height: 0; background: #000; overflow: hidden; border: 2px solid #101113; }
.am-chin { display: flex; align-items: center; gap: 8px; padding: 8px 10px; }
.am-chin-led { width: 8px; height: 8px; border-radius: 50%; background: #5fdc7a; box-shadow: 0 0 5px 1px #5fdc7a; flex: none; }
.am-chin-brand { font-size: 10px; letter-spacing: 0.12em; text-transform: uppercase; color: #8a8d93; }
.am-neck { width: 90px; height: 20px; background: #2b2d31; border: 3px solid #17181a; border-top: none; clip-path: polygon(15% 0, 85% 0, 100% 100%, 0 100%); }
.am-base { width: 180px; height: 12px; background: #2b2d31; border: 3px solid #17181a; border-top: none; }
.am-crt { position: absolute; inset: 0; transform: scaleY(0.02); opacity: 0; transition: transform 220ms ease-out, opacity 120ms ease-out; }
.am-crt.is-on { transform: scaleY(1); opacity: 1; }
@media (prefers-reduced-motion: reduce) { .am-crt { transition: none; transform: scaleY(1); opacity: 1; } }
.am-scanlines { position: absolute; inset: 0; pointer-events: none; background: repeating-linear-gradient(0deg, rgba(255,255,255,0.035) 0px, rgba(255,255,255,0.035) 1px, transparent 1px, transparent 3px); mix-blend-mode: overlay; z-index: 2; }
.am-vignette { position: absolute; inset: 0; pointer-events: none; box-shadow: inset 0 0 60px 12px rgba(0,0,0,0.85); z-index: 2; }
.am-connecting { color: #5fdc7a; padding: 20px; font-size: 13px; }
.am-desktop { position: absolute; inset: 0; display: flex; flex-direction: column; background: #03170c; color: #c9ffd6; font-size: 12px; }
.am-topbar { display: flex; align-items: center; gap: 8px; padding: 6px 10px; background: #051f10; border-bottom: 1px solid #1f4a2c; flex: none; }
.am-led { width: 8px; height: 8px; border-radius: 50%; flex: none; }
.am-topbar-name { color: #eafff0; font-weight: 600; }
.am-badge { font-size: 10px; padding: 1px 6px; border: 1px solid #1f4a2c; color: #9df0b0; }
.am-topbar-spacer { flex: 1; }
.am-clock { color: #5fdc7a99; }
.am-body { flex: 1; display: flex; min-height: 0; }
.am-dock { display: flex; flex-direction: column; gap: 2px; padding: 8px 4px; background: #02130a; border-right: 1px solid #1f4a2c; flex: none; overflow-y: auto; }
.am-dock-item { display: flex; flex-direction: column; align-items: center; gap: 2px; background: none; border: 1px solid transparent; color: #5fdc7a99; cursor: pointer; padding: 6px 8px; font-family: inherit; font-size: 9px; }
.am-dock-item.is-active { color: #eafff0; border-color: #1f4a2c; background: #0a2a16; }
.am-dock-icon { font-size: 14px; }
.am-window { flex: 1; display: flex; flex-direction: column; min-width: 0; }
.am-window-titlebar { display: flex; align-items: center; gap: 8px; padding: 5px 8px; background: #0a2a16; border-bottom: 1px solid #1f4a2c; flex: none; }
.am-dots { display: flex; gap: 3px; }
.am-dots i { width: 6px; height: 6px; border-radius: 50%; background: #1f4a2c; display: block; }
.am-window-title { color: #9df0b0; flex: 1; font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; }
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
.am-crt:has(.am-dashboard) .am-scanlines, .am-crt:has(.am-dashboard) .am-vignette { display: none; }
@media (max-width: 480px) {
  .am-body { flex-direction: column; }
  .am-dock { flex-direction: row; width: 100%; border-right: none; border-bottom: 1px solid #1f4a2c; overflow-x: auto; overflow-y: hidden; }
  .am-dock-item { flex-direction: row; }
}
`;
