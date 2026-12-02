import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type MouseEvent,
  type MutableRefObject,
  type ReactNode,
  type RefObject,
} from "react";
import { STATE_TEXT } from "../lib/cards";
import { fmtCost } from "../lib/format";
import type { Card, WaitingEntry } from "../lib/types";
import { openRunLog } from "../panel/Panel";
import { focusNode, openCard, setView, store, useStore } from "../store";
import { openNewSession } from "../terminal/HerdrOverlay";
import "../styles/office.css";
import { drawOffice, hitTest, pcHit, roomHit, zoomIconHit } from "./office/draw";
import { ChatConsole, endSession, renameSession, RUN_ID } from "./office/ChatConsole";
import { HistoryView } from "./HistoryView";
import { AgentSettings } from "./office/AgentSettings";
import { UsagePanel } from "./office/UsagePanel";
import { DecisionBox } from "./office/DecisionBox";
import type { Decision } from "./office/decisions";
import { scrollTarget, teamOf, usePan } from "./office/camera";
import { Envelopes } from "./office/envelopes";
import { Bottlenecks } from "./office/Bottlenecks";
import { OfficeCamera } from "./office/OfficeCamera";
import { bottlenecksOf, PoseClock } from "./office/timing";
import { Walks } from "./office/walk";
import {
  CTO_ID,
  CTO_TEAM,
  EMPTY_LAYOUT,
  layoutOffice,
  officeStats,
  officeOfHosts,
  unhost,
  type OfficeHost,
  Seating,
  type Office,
  type OfficeLayout,
} from "./office/model";

function redraw(
  canvas: HTMLCanvasElement,
  office: Office,
  selectedId: string | null,
  placed: MutableRefObject<OfficeLayout>,
  zoomed: boolean,
  walks: Walks,
  envelopes: Envelopes,
  animate: boolean,
  cache: { key: string },
  magnify: number,
): boolean {
  // Magnified, the floor is laid out that many times the viewport and the scroller pans over it.
  canvas.style.width = `${magnify * 100}%`;
  // The floor fills the height left under the board and toolbar, not the whole scroller.
  const wrap = canvas.parentElement;
  const top = wrap ? canvas.getBoundingClientRect().top - wrap.getBoundingClientRect().top + wrap.scrollTop : 0;
  // A short screen still gets a readable floor: at least 60% of the scroller, the rest scrolls.
  const room = wrap
    ? Math.max(240, wrap.clientHeight * 0.6, wrap.clientHeight - top)
    : canvas.getBoundingClientRect().height;
  const available = room * magnify;
  const initialBounds = canvas.getBoundingClientRect();
  const scale = initialBounds.width / magnify < 520 ? 1 : 2;
  const now = performance.now();
  // The floor plan changes only with the data (a new effect, a new cache) or the canvas size, not every frame.
  const key = `${initialBounds.width}:${available}:${scale}`;
  if (cache.key !== key) {
    placed.current = layoutOffice(office, initialBounds.width, available, scale);
    cache.key = key;
  }
  const view = `${zoomed ? office.teams.map((team) => team.key).join("+") : "floor"}:${Math.round(initialBounds.width)}`;
  walks.update(placed.current, view, now, animate);
  const walkers = walks.walkers(now);
  envelopes.update(placed.current, view, now, animate, (id) => walks.arrivesAt(id));
  const flight = envelopes.inFlight(now);
  canvas.style.height = `${Math.max(available, placed.current.height)}px`;
  const bounds = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  const width = Math.max(1, Math.round(bounds.width * ratio));
  const height = Math.max(1, Math.round(bounds.height * ratio));
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const context = canvas.getContext("2d");
  const moving = walkers.size > 0 || flight.active;
  if (!context) return moving;
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  drawOffice(context, placed.current, now, selectedId, walkers, flight.envelopes);
  return moving;
}

function useOfficeCanvas(
  canvasRef: RefObject<HTMLCanvasElement>,
  office: Office,
  selectedId: string | null,
  placed: MutableRefObject<OfficeLayout>,
  zoomed: boolean,
  magnify: number,
): void {
  const walks = useRef(new Walks());
  const envelopes = useRef(new Envelopes());
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    let frame = 0;
    let lastPaint = -Infinity;
    let walking = false;
    const cache = { key: "" };
    const paint = () => {
      walking = redraw(canvas, office, selectedId, placed, zoomed, walks.current, envelopes.current, !reduced, cache, magnify);
    };
    const tick = (now: number) => {
      // Smooth frames while someone walks between rooms; the pixel-art idle loop needs only 8 a second.
      if (now - lastPaint >= (walking ? 40 : 125)) {
        paint();
        lastPaint = now;
      }
      frame = requestAnimationFrame(tick);
    };
    const syncAnimation = () => {
      cancelAnimationFrame(frame);
      if (document.hidden) return;
      paint();
      lastPaint = performance.now();
      if (!reduced && !document.hidden) frame = requestAnimationFrame(tick);
    };
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(syncAnimation);
    observer?.observe(canvas);
    document.addEventListener("visibilitychange", syncAnimation);
    window.addEventListener("resize", syncAnimation);
    syncAnimation();
    return () => {
      observer?.disconnect();
      document.removeEventListener("visibilitychange", syncAnimation);
      window.removeEventListener("resize", syncAnimation);
      cancelAnimationFrame(frame);
    };
  }, [canvasRef, office, placed, selectedId, zoomed, magnify]);
}

/** Glides the scroller to a found agent's desk after the next paint (the layout is ready then). */
function useFlyTo(
  id: string | null,
  wrapRef: RefObject<HTMLDivElement>,
  canvasRef: RefObject<HTMLCanvasElement>,
  placed: MutableRefObject<OfficeLayout>,
  view: string,
): void {
  useEffect(() => {
    if (!id) return;
    let frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => {
        const wrap = wrapRef.current;
        const canvas = canvasRef.current;
        const desk = placed.current.desks.find((item) => item.employee.id === id);
        if (!wrap || !canvas || !desk) return;
        const [box, sheet] = [wrap.getBoundingClientRect(), canvas.getBoundingClientRect()];
        const offset = { left: wrap.scrollLeft + sheet.left - box.left, top: wrap.scrollTop + sheet.top - box.top };
        const target = scrollTarget(desk, offset, { width: wrap.clientWidth, height: wrap.clientHeight });
        wrap.scrollTo?.({ ...target, behavior: "smooth" });
      });
    });
    return () => cancelAnimationFrame(frame);
  }, [id, wrapRef, canvasRef, placed, view]);
}

/** One button per team: zoom the floor to that team's office (shared with a related team); "Whole floor" goes back. */
function TeamZoom({
  teams,
  zoom,
  setZoom,
}: {
  teams: Office["teams"];
  zoom: string | null;
  setZoom: (key: string | null) => void;
}) {
  return (
    <nav className="office-zoom" aria-label="Zoom to a team">
      <button type="button" aria-pressed={zoom === null} onClick={() => setZoom(null)}>
        Whole floor
      </button>
      {teams.map((team) => (
        <button
          key={team.key}
          type="button"
          aria-pressed={zoom === team.key}
          onClick={() => setZoom(zoom === team.key ? null : team.key)}
        >
          {team.label}
          <span>{team.employees.filter((employee) => employee.sessions > 0 || employee.fixed).length}</span>
        </button>
      ))}
    </nav>
  );
}

/** The whiteboard over the floor: the day's numbers at a glance. "Waiting on you" opens the Decision box's list. */
function OfficeBoard({ office, waiting, find }: { office: Office; waiting: number; find: (id: string) => void }) {
  const stats = useMemo(() => officeStats(office), [office]);
  // Time in state needs the agents' history across updates, so the clock lives as long as the board.
  const clock = useRef(new PoseClock());
  const held = useMemo(() => {
    const now = Date.now() / 1000;
    const employees = office.teams.flatMap((team) => team.employees);
    return { now, items: bottlenecksOf(employees, clock.current.stamp(employees, now), now) };
  }, [office]);
  const tiles: { label: string; value: string; tone?: string }[] = [
    { label: "Sessions", value: String(stats.sessions) },
    { label: "Working", value: String(stats.working), tone: stats.working ? "busy" : undefined },
    { label: "Helpers busy", value: String(stats.helpers) },
    { label: "Waiting on you", value: String(waiting), tone: waiting ? "alert" : undefined },
    { label: "Finished", value: String(stats.finished), tone: stats.finished ? "done" : undefined },
    {
      label: "Tasks done",
      value: stats.tasksTotal ? `${stats.tasksDone}/${stats.tasksTotal}` : "—",
      tone: stats.blocked ? "alert" : undefined,
    },
    { label: "Blocked", value: String(stats.blocked), tone: stats.blocked ? "alert" : undefined },
    { label: "Stuck", value: String(stats.stuck), tone: stats.stuck ? "alert" : undefined },
    { label: "Spend", value: fmtCost(stats.cost) },
  ];
  return (
    <section className="office-board" aria-label="Office board">
      <h2>{office.name || "Company"} · today</h2>
      <dl>
        {tiles.map((tile) => (
          <div key={tile.label} className={tile.tone ? `office-board-${tile.tone}` : undefined}>
            <dt>{tile.label}</dt>
            <dd>{tile.value}</dd>
          </div>
        ))}
      </dl>
      <Bottlenecks items={held.items} now={held.now} find={find} />
    </section>
  );
}

function AccessibleEmployees({ office, select }: { office: Office; select: (id: string) => unknown }) {
  return (
    <div className="office-visually-hidden" aria-label="Office employees">
      {office.teams
        .flatMap((team) => team.employees)
        .map((employee) => (
          <button
            key={`${employee.cardKey}-${employee.role}-${employee.id}`}
            type="button"
            onClick={() => select(employee.id)}
          >
            {employee.person ? `${employee.person} (${employee.name})` : employee.name},{" "}
            {STATE_TEXT[employee.pose] || employee.pose}
          </button>
        ))}
    </div>
  );
}

/** A session's live console: its card, full screen, on the Terminal tab (that session's herdr pane). */
function openConsole(key: string): void {
  openCard(key);
  store.set({ tab2: "terminal" });
}

/** A small right-click menu at the click point; closes on Escape or a click outside. */
function useMenu(close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.querySelector("button")?.focus();
    const away = (event: Event) => {
      if (!ref.current?.contains(event.target as Node)) close();
    };
    const key = (event: KeyboardEvent) => event.key === "Escape" && close();
    window.addEventListener("mousedown", away);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("mousedown", away);
      window.removeEventListener("keydown", key);
    };
  }, [close]);
  return ref;
}

/** Right-click on the CTO's office: start a session, the chat with every session, the herdr console, plan usage. */
function CtoMenu({
  at,
  close,
  chat,
  usage,
  history,
  settings,
}: {
  at: { x: number; y: number };
  close: () => void;
  chat: () => void;
  usage: () => void;
  history: () => void;
  settings: () => void;
}) {
  const ref = useMenu(close);
  const run = (action: () => void) => () => {
    close();
    action();
  };
  return (
    <div ref={ref} className="office-menu" role="menu" style={{ left: at.x, top: at.y }}>
      <button
        type="button"
        role="menuitem"
        onClick={(event) => {
          const anchor = event.currentTarget;
          close();
          void openNewSession(anchor);
        }}
      >
        New conversation
      </button>
      <button type="button" role="menuitem" onClick={run(chat)}>
        Open chat
      </button>
      <button type="button" role="menuitem" onClick={run(() => setView("herdr"))}>
        Open console
      </button>
      <button type="button" role="menuitem" onClick={run(usage)}>
        Open usage information
      </button>
      <button type="button" role="menuitem" onClick={run(history)}>
        History
      </button>
      <button type="button" role="menuitem" onClick={run(settings)} title="Applies to new sessions only">
        Default agent settings
      </button>
    </div>
  );
}

/** A scrollable modal over the Office: the CTO's usage view or the session history. */
function OfficeModal({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  useEffect(() => {
    const key = (event: KeyboardEvent) => event.key === "Escape" && close();
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [close]);
  return (
    <div className="office-usage-backdrop" onMouseDown={(event) => event.target === event.currentTarget && close()}>
      <section className="office-usage" role="dialog" aria-modal="true" aria-label={title}>
        <header>
          <h2>{title}</h2>
          <button type="button" onClick={close}>
            Close
          </button>
        </header>
        {children}
      </section>
    </div>
  );
}

// Stable empty values: a selector returning a fresh [] or {} on every read makes React re-render forever.
const NO_PANES: Record<string, string> = {};
const NO_WAITING: WaitingEntry[] = [];

/** The right-click menu of a session's office: its chat, its card, its live console, or end it. */
function OfficeMenu({
  menu,
  card,
  pane,
  close,
  chat,
  settings,
}: {
  menu: { key: string; x: number; y: number };
  card: Card | undefined;
  pane: Record<string, string>;
  close: () => void;
  chat: (key: string) => void;
  settings: (sid: string) => void;
}) {
  const ref = useMenu(close);
  if (!card) return null;
  const sid = card.sessions[0]?.id;
  const sessionPane = pane[sid || ""];
  const run = (action: () => void) => () => {
    close();
    action();
  };
  return (
    <div ref={ref} className="office-menu" role="menu" style={{ left: menu.x, top: menu.y }}>
      <button type="button" role="menuitem" onClick={run(() => chat(card.key))}>
        Open chat conversation
      </button>
      <button type="button" role="menuitem" onClick={run(() => openCard(card.key))}>
        Open dashboard
      </button>
      <button type="button" role="menuitem" onClick={run(() => openConsole(card.key))}>
        Open console
      </button>
      <button type="button" role="menuitem" disabled={!sid} onClick={run(() => sid && settings(sid))}>
        Agent settings
      </button>
      <button
        type="button"
        role="menuitem"
        disabled={!sessionPane}
        title={
          sessionPane ? "Renames the herdr tab and sends /rename to the session" : "This session has no herdr pane"
        }
        onClick={(event) => {
          const anchor = event.currentTarget;
          close();
          renameSession(card, sessionPane, anchor);
        }}
      >
        Rename
      </button>
      <button
        type="button"
        role="menuitem"
        className="danger"
        disabled={!sessionPane}
        title={sessionPane ? "" : "This session has no herdr pane"}
        onClick={(event) => {
          const anchor = event.currentTarget;
          close();
          endSession(card, sessionPane, anchor);
        }}
      >
        End session
      </button>
    </div>
  );
}


/** The Office: one building and one CTO for every host. With linked hosts, each host's sessions sit in that host's own
 * sessions office beside the CTO's ("Local host", then each linked host); with none it is the one office it always was. */
export function OfficeView() {
  const node = useStore((s) => s.node);
  const nodes = useStore((s) => s.nodes);
  const nodeStates = useStore((s) => s.nodeStates);
  const state = useStore((s) => s.state);
  const hosts = useMemo<OfficeHost[]>(
    () =>
      [{ id: "", label: "Local host" }, ...nodes].map((host) => ({
        id: host.id,
        label: host.label,
        state: host.id === node ? state : (nodeStates[host.id]?.state ?? null),
        offline: host.id !== node && Boolean(nodeStates[host.id]?.offline),
      })),
    [node, nodes, nodeStates, state],
  );
  return <OfficeBuilding hosts={hosts} />;
}

/** The shared floor. Anything opened in a host's office focuses that host first, so what opens talks to it. */
function OfficeBuilding({ hosts }: { hosts: OfficeHost[] }) {
  // Desks stay put while agents work: sessions keep the order they arrived in and subagents keep their seats.
  const seating = useRef(new Seating());
  const office = useMemo(() => seating.current.apply(officeOfHosts(hosts)), [hosts]);
  const anyState = hosts.some((host) => host.state);
  /** A session office's host and the card it belongs to, as that host knows it. */
  const sessionAt = (key: string | null) => {
    const team = key ? office.teams.find((item) => item.key === key && item.key !== CTO_TEAM) : undefined;
    if (!team) return null;
    const host = team.host || "";
    const raw = unhost(host, team.key);
    const known = hosts.find((item) => item.id === host)?.state;
    const card = known?.cards.find((item) => item.key === raw);
    return card ? { host, card, panes: known?.session_panes || NO_PANES } : null;
  };
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const placed = useRef<OfficeLayout>(EMPTY_LAYOUT);
  const [consoleId, setConsoleId] = useState<string | null>(null);
  const [chatKey, setChatKey] = useState<string | undefined>(undefined);
  const [usage, setUsage] = useState(false);
  const [history, setHistory] = useState(false);
  /** Whose agent settings are open: "" for the CTO default, a session id, or null when closed. */
  const [agentSettings, setAgentSettings] = useState<string | null>(null);
  const [chatWorker, setChatWorker] = useState<string | undefined>(undefined);
  const [menu, setMenu] = useState<{ key: string; x: number; y: number } | null>(null);
  const waiting = useMemo<Decision[]>(
    () =>
      hosts.flatMap((host) =>
        (host.state?.waiting || NO_WAITING).map((entry) => ({
          ...entry,
          host: host.id,
          pane: typeof entry.id === "string" ? host.state?.session_panes?.[entry.id] : null,
        })),
      ),
    [hosts],
  );
  const menuSession = menu && menu.key !== CTO_TEAM ? sessionAt(menu.key) : null;
  /** Right-click on a session's office: a menu for that session, on its host. */
  const contextCanvas = (event: MouseEvent<HTMLCanvasElement>) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    const key = roomHit(placed.current, event.clientX - bounds.left, event.clientY - bounds.top);
    const session = sessionAt(key);
    if (!key || (key !== CTO_TEAM && !session)) return;
    event.preventDefault();
    if (session) focusNode(session.host);
    setMenu({ key, x: event.clientX - bounds.left, y: event.clientY - bounds.top });
  };
  const [zoom, setZoom] = useState<string | null>(null);
  const zoomTeams = useMemo(() => office.teams.filter((team) => team.key === zoom), [office, zoom]);
  const zoomTeam = zoomTeams.length ? zoom : null;
  const shown = useMemo(() => (zoomTeams.length ? { ...office, teams: zoomTeams } : office), [office, zoomTeams]);
  const employees = useMemo(() => office.teams.flatMap((team) => team.employees), [office]);
  const ctoName = employees.find((employee) => employee.id === CTO_ID)?.person || "CTO";
  const [found, setFound] = useState<string | null>(null);
  const [magnify, setMagnify] = useState(1);
  const wrapRef = useRef<HTMLDivElement>(null);
  const pan = usePan(wrapRef);
  useOfficeCanvas(canvasRef, shown, found, placed, Boolean(zoomTeam), magnify);
  /** A found agent: zoom to its team, ring its desk and glide the view to it once the floor is drawn. */
  const find = (id: string | null) => {
    setFound(id);
    if (id) setZoom(teamOf(office, id));
  };
  useFlyTo(found, wrapRef, canvasRef, placed, `${zoomTeam}:${magnify}`);
  /** An agent, or its screen, opens what that screen shows: the agent's card, or every session for the CTO. Named
   * staff with no session have nothing to open. */
  const open = (id: string | null): boolean => {
    if (!id) return false;
    if (id === CTO_ID) {
      setConsoleId(CTO_ID);
      return true;
    }
    const agent = employees.find((employee) => employee.id === id);
    if (!agent?.cardKey) return false;
    focusNode(agent.host || "");
    const agentId = unhost(agent.host, agent.id);
    // A subagent, implementer run or shell opens live in the chat console (an older worker record its run log); a leader its console.
    if (agent.role === "worker" && !RUN_ID.test(agentId)) openRunLog(agent.cardKey, agentId);
    else if (agent.role !== "lead") {
      setChatKey(agent.cardKey);
      setChatWorker(agentId);
      setConsoleId(CTO_ID);
    } else openConsole(agent.cardKey);
    return true;
  };
  const clickCanvas = (event: MouseEvent<HTMLCanvasElement>) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top;
    // The magnifier zooms into that office (or back out); anywhere else in a session's office opens its console.
    if (pan.dragged()) return;
    const icon = zoomIconHit(placed.current, x, y);
    if (icon) return setZoom(zoomTeam ? null : icon);
    if (open(pcHit(placed.current, x, y)) || open(hitTest(placed.current, x, y))) return;
    const session = sessionAt(roomHit(placed.current, x, y));
    if (session) {
      focusNode(session.host);
      openConsole(session.card.key);
    }
  };
  if (!employees.length)
    return <div className="office-empty">{anyState ? "No live sessions" : "Not reachable yet"}</div>;
  return (
    <section className="office-view" aria-label="Live session office">
      <div className="office-canvas-wrap" ref={wrapRef}>
        <OfficeBoard office={office} waiting={waiting.length} find={find} />
        <DecisionBox waiting={waiting} />
        <div className="office-toolbar">
          <OfficeCamera employees={employees} magnify={magnify} setMagnify={setMagnify} find={find} />
          <TeamZoom teams={office.teams} zoom={zoomTeam} setZoom={setZoom} />
        </div>
        <canvas
          ref={canvasRef}
          className="office-canvas"
          onClick={clickCanvas}
          onContextMenu={contextCanvas}
          {...pan.handlers}
          aria-hidden="true"
        />
        {menu?.key === CTO_TEAM && (
          <CtoMenu
            at={menu}
            close={() => setMenu(null)}
            chat={() => {
              setChatKey(undefined);
              setChatWorker(undefined);
              setConsoleId(CTO_ID);
            }}
            usage={() => setUsage(true)}
            history={() => setHistory(true)}
            settings={() => setAgentSettings("")}
          />
        )}
        {menu && menu.key !== CTO_TEAM && (
          <OfficeMenu
            menu={menu}
            card={menuSession?.card}
            pane={menuSession?.panes || NO_PANES}
            close={() => setMenu(null)}
            chat={(key) => {
              setChatKey(key);
              setChatWorker(undefined);
              setConsoleId(CTO_ID);
            }}
            settings={setAgentSettings}
          />
        )}
      </div>
      <AccessibleEmployees office={office} select={open} />
      {consoleId === CTO_ID && (
        <ChatConsole
          key={`${chatKey || "all"}:${chatWorker || ""}`}
          initial={chatKey}
          initialWorker={chatWorker}
          close={() => {
            setConsoleId(null);
            setChatKey(undefined);
            setChatWorker(undefined);
          }}
          title={`${ctoName} · all sessions`}
        />
      )}
      {usage && (
        <OfficeModal title="Usage" close={() => setUsage(false)}>
          <UsagePanel />
        </OfficeModal>
      )}
      {history && (
        <OfficeModal title="History" close={() => setHistory(false)}>
          <HistoryView />
        </OfficeModal>
      )}
      {agentSettings !== null && (
        <OfficeModal
          title={agentSettings ? "Agent settings" : "Default agent settings"}
          close={() => setAgentSettings(null)}
        >
          <AgentSettings key={agentSettings} sid={agentSettings || undefined} close={() => setAgentSettings(null)} />
        </OfficeModal>
      )}
    </section>
  );
}
