import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../state/atoms";
import { goTo } from "../navigation";
import { isAdmin } from "../account";
import { useLayoutEffect, useEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from "react";
import type { Card, DashState } from "../lib/types";
import { InfoTab, RunsList, prepareRunLog } from "../panel/InfoTab";
import { WithSidebar } from "../panel/SessionSidebar";
import { CardTerminal } from "../terminal/CardTerminal";
import { IssuesPanel } from "./office/IssuesPanel";
import { closePanel, focusNode, openCard, store, toggleFavourite } from "../state";
import { AgentTabsProvider, type AgentTab } from "./paperclip/AgentTabs";
import { AssistChat, ctoCard } from "./office/AssistChat";
import { openNewSession } from "../terminal/HerdrOverlay";
import "../styles/office.css";
import { ChatConsole, endSession, renameSession, RUN_ID } from "./office/ChatConsole";
import { HistoryView } from "./HistoryView";
import { AgentSettings } from "./office/AgentSettings";
import { UsagePanel, UsageStrip } from "./office/UsagePanel";
import { CTO_ID, CTO_TEAM, officeOfHosts, unhost, type OfficeHost } from "./office/model";
import { PaperclipOffice } from "./paperclip/PaperclipOffice";
import { OfficeSlotsContext } from "./paperclip/officeSlots";
import { RunningSessions } from "./office/RunningSessions";
import { CtoTasks, type CtoTask } from "./office/CtoTasks";
import { useOfficeHosts } from "./office/useOfficeHosts";
import { AGENT_MENU_EVENT, type AgentMenuDetail } from "./paperclip/Character";
import { useStore as useOfficeStore } from "../../vendor/paperclip-office/src/adapters/store";

function openConsole(key: string): void {
  openCard(key);
  store.set({ tab2: "terminal" });
}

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

function CtoMenu({
  at,
  close,
  chat,
  tasks,
  usage,
  history,
  settings,
}: {
  at: { x: number; y: number };
  close(): void;
  chat(): void;
  tasks(): void;
  usage(): void;
  history(): void;
  settings(): void;
}) {
  const ref = useMenu(close);
  const run = (action: () => void) => () => {
    close();
    action();
  };
  return (
    <div ref={ref} className="office-menu" role="menu" style={{ left: at.x, top: at.y }}>
      <button type="button" role="menuitem" onClick={run(() => goTo("cto"))}>
        CTO workspace
      </button>
      {isAdmin() && (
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
      )}
      <button type="button" role="menuitem" onClick={run(chat)}>
        Open chat
      </button>
      {isAdmin() && (
        <button type="button" role="menuitem" onClick={run(() => goTo("herdr"))}>
          Open console
        </button>
      )}
      <button type="button" role="menuitem" onClick={run(tasks)}>
        All session tasks
      </button>
      <button type="button" role="menuitem" onClick={run(usage)}>
        Open usage information
      </button>
      <button type="button" role="menuitem" onClick={run(history)}>
        History
      </button>
      {isAdmin() && (
        <button type="button" role="menuitem" onClick={run(settings)} title="Applies to new sessions only">
          Default agent settings
        </button>
      )}
    </div>
  );
}

function OfficeModal({ title, close, children }: { title: string; close(): void; children: ReactNode }) {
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

const NO_PANES: Record<string, string> = {};

function OfficeMenu({
  menu,
  host,
  card,
  pane,
  close,
  chat,
  settings,
}: {
  menu: { key: string; x: number; y: number };
  host: string;
  card: Card | undefined;
  pane: Record<string, string>;
  close(): void;
  chat(key: string): void;
  settings(sid: string): void;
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
      {isAdmin() && (
        <button type="button" role="menuitem" onClick={run(() => openConsole(card.key))}>
          Open console
        </button>
      )}
      {isAdmin() && (
        <button type="button" role="menuitem" disabled={!sid} onClick={run(() => sid && settings(sid))}>
          Agent settings
        </button>
      )}
      {isAdmin() && (
        <button
          type="button"
          role="menuitem"
          onClick={run(() => {
            // The favourite is stored on the session's own host, which toggleFavourite posts to.
            focusNode(host);
            void toggleFavourite(card.key);
          })}
        >
          {card.favourite ? "Remove from favourites" : "Add to favourites"}
        </button>
      )}
      {isAdmin() && (
        <button
          type="button"
          role="menuitem"
          disabled={!sessionPane}
          onClick={(event) => {
            const anchor = event.currentTarget;
            close();
            renameSession(card, sessionPane, anchor);
          }}
        >
          Rename
        </button>
      )}
      {isAdmin() && (
        <button
          type="button"
          role="menuitem"
          className="danger"
          disabled={!sessionPane}
          onClick={(event) => {
            const anchor = event.currentTarget;
            close();
            endSession(card, sessionPane, anchor);
          }}
        >
          End session
        </button>
      )}
    </div>
  );
}

export function OfficeView() {
  return <OfficeBuilding hosts={useOfficeHosts()} />;
}

function useOfficeBuilding(hosts: OfficeHost[]) {
  const office = useMemo(() => officeOfHosts(hosts), [hosts]);
  const selectedId = useOfficeStore((s) => s.selectedId);
  const selected = office.teams.flatMap((team) => team.employees).find((agent) => agent.id === selectedId);
  const [chat, setChat] = useState<{ key?: string; worker?: string } | null>(null);
  const [tasks, setTasks] = useState(false);
  const [usage, setUsage] = useState(false);
  const [history, setHistory] = useState(false);
  const [agentSettings, setAgentSettings] = useState<string | null>(null);
  const [menu, setMenu] = useState<{ key: string; x: number; y: number } | null>(null);
  const sessionAt = (key: string) => {
    const team = office.teams.find((item) => item.key === key && item.key !== CTO_TEAM);
    if (!team) return null;
    const host = team.host || "";
    const state = hosts.find((item) => item.id === host)?.state;
    const card = state?.cards.find((item) => item.key === unhost(host, team.key));
    return card ? { host, card, panes: state?.session_panes || NO_PANES } : null;
  };
  const menuSession = menu ? sessionAt(menu.key) : null;
  useAgentMenu(office, setMenu);
  useLayoutEffect(() => {
    if (selectedId !== CTO_ID) return;
    useOfficeStore.setState({ selectedId: null, fullscreenAgentId: null });
    goTo("cto");
  }, [selectedId]);
  useEffect(() => {
    if (!selected || selectedId === CTO_ID) return;
    focusNode(selected.host || "");
    closePanel();
    const id = unhost(selected.host, selected.id);
    if (selected.role === "worker" && !RUN_ID.test(id)) {
      prepareRunLog(id, selected.cardKey);
      store.set({ openRun: id });
    }
  }, [selectedId]);
  const go = (path: string) => {
    const key = path.match(/^\/issues\/(.+)$/)?.[1];
    if (!key) return;
    const session = sessionAt(key);
    if (session) {
      focusNode(session.host);
      openCard(session.card.key);
    }
  };
  return {
    hosts,
    office,
    selected,
    chat,
    setChat,
    tasks,
    setTasks,
    usage,
    setUsage,
    history,
    setHistory,
    agentSettings,
    setAgentSettings,
    menu,
    setMenu,
    menuSession,
    go,
  };
}

/** Right-click on a character: the CTO opens the office menu, anyone else their session's menu, at the pointer. */
function useAgentMenu(
  office: ReturnType<typeof officeOfHosts>,
  setMenu: (menu: { key: string; x: number; y: number }) => void,
) {
  const current = useRef(office);
  current.current = office;
  useEffect(() => {
    const open = (event: Event) => {
      const { agentId, x, y } = (event as CustomEvent<AgentMenuDetail>).detail;
      const team =
        agentId === CTO_ID
          ? CTO_TEAM
          : current.current.teams.find((item) => item.key !== CTO_TEAM && item.employees.some((e) => e.id === agentId))
              ?.key;
      if (team) setMenu({ key: team, x, y });
    };
    window.addEventListener(AGENT_MENU_EVENT, open);
    return () => window.removeEventListener(AGENT_MENU_EVENT, open);
  }, [setMenu]);
}

/** The browser's own menu would cover the agent menu on the floor canvas. */
const noCanvasMenu = (event: MouseEvent) => {
  if (event.target instanceof HTMLCanvasElement) event.preventDefault();
};

const FLOOR_FULLSCREEN = '.office-paperclip button:is([aria-label="Fullscreen"], [aria-label="Exit fullscreen"])';

/** The floor's own fullscreen button takes the whole Office instead, so the running sessions stay on the screen. */
const officeFullscreen = (event: MouseEvent<HTMLElement>) => {
  if (!(event.target instanceof Element) || !event.target.closest(FLOOR_FULLSCREEN)) return;
  event.stopPropagation();
  if (document.fullscreenElement) void document.exitFullscreen();
  else void event.currentTarget.requestFullscreen?.();
};

function OfficeBuilding({ hosts }: { hosts: OfficeHost[] }) {
  const model = useOfficeBuilding(hosts);
  const { go } = model;
  const state = useAtomValue(atoms.state);
  const render = (tab: AgentTab, agentId: string, close: () => void) => agentTab(model, state, tab, agentId, close);
  const [roster, setRoster] = useState<HTMLElement | null>(null);
  const [pane, setPane] = useState<HTMLElement | null>(null);
  return (
    <div className="office-stack">
      <UsageStrip />
      <section
        className="office-view"
        aria-label="Live session office"
        onContextMenu={noCanvasMenu}
        onClickCapture={officeFullscreen}
      >
        <RunningSessions slot={setRoster} />
        <div className="office-pane" ref={setPane}>
          <AgentTabsProvider
            value={{
              render,
              tabsFor: (id) =>
                model.office.teams.flatMap((team) => team.employees).find((agent) => agent.id === id)?.role === "lead"
                  ? ["Information", ...(isAdmin() ? ["Console" as const] : []), "Chat", "Status", "Issues", "Runs"]
                  : ["Information", ...(isAdmin() ? ["Console" as const] : []), "Chat", "Status", "Runs"],
            }}
          >
            <OfficeSlotsContext.Provider value={{ docked: true, roster, pane }}>
              <PaperclipOffice hosts={hosts} go={go} />
            </OfficeSlotsContext.Provider>
          </AgentTabsProvider>
        </div>
        <OfficeMenus model={model} />
        <OfficeDialogs model={model} />
      </section>
    </div>
  );
}

type BuildingModel = ReturnType<typeof useOfficeBuilding>;
function agentTab(model: BuildingModel, state: DashState | null, tab: AgentTab, agentId: string, close: () => void) {
  if (agentId === CTO_ID) return null;
  const content = agentTabBody(model, state, tab, agentId, close);
  const agent = model.office.teams.flatMap((team) => team.employees).find((item) => item.id === agentId);
  const card = agent && state?.cards.find((item) => item.key === agent.cardKey);
  return card && state && content ? (
    <WithSidebar card={card} state={state}>
      {content}
    </WithSidebar>
  ) : (
    content
  );
}

function agentTabBody(
  model: BuildingModel,
  state: DashState | null,
  tab: AgentTab,
  agentId: string,
  close: () => void,
) {
  const agent = model.office.teams.flatMap((team) => team.employees).find((item) => item.id === agentId);
  if (!agent) return null;
  const then = (action: () => void) => () => {
    close();
    action();
  };
  const card = state?.cards.find((item) => item.key === agent.cardKey);
  if (!card || !state) return null;
  if (tab === "Console") return <CardTerminal card={card} />;
  if (tab === "Issues") return <IssuesPanel issues={card.issues} />;
  if (tab === "Runs")
    return (
      <div className="retro-panel">
        <RunsList card={card} state={state} />
      </div>
    );
  const id = unhost(agent.host, agent.id);
  if (tab === "Chat")
    return (
      <AssistChat
        mode={agent.role === "lead" ? "lead" : "worker"}
        host={agent.host}
        cardKey={agent.cardKey}
        workerId={agent.role === "lead" ? undefined : id}
      />
    );
  const team = model.office.teams.find((item) => item.employees.some((employee) => employee.id === agent.id));
  return (
    <>
      <div className="office-agent-actions" aria-label="Session actions">
        {team && (
          <button
            type="button"
            aria-haspopup="menu"
            onClick={then(() => model.setMenu({ key: team.key, x: 16, y: 56 }))}
          >
            Session actions
          </button>
        )}
      </div>
      {/* InfoTab's layout rules are scoped to the side panel's .retro-panel root. */}
      <div className="retro-panel">
        <InfoTab
          card={card}
          state={state}
          openRun={agent.role === "worker" && !RUN_ID.test(id) ? id : null}
          showTasks={false}
        />
      </div>
    </>
  );
}

/** A CTO task row swaps the window to its session's agent, or opens the session's dashboard when it has no office. */
function openTaskSession(model: BuildingModel, task: CtoTask) {
  const leader = model.office.teams.find((team) => team.key === task.office)?.employees[0];
  if (leader) {
    useOfficeStore.setState({ selectedId: leader.id });
    return;
  }
  focusNode(task.host);
  openCard(task.card.key);
}

function OfficeMenus({ model }: { model: BuildingModel }) {
  const { menu, setMenu, setChat, setUsage, setHistory, setAgentSettings, menuSession } = model;
  return (
    <>
      {menu?.key === CTO_TEAM && (
        <CtoMenu
          at={menu}
          close={() => setMenu(null)}
          chat={() => setChat({})}
          tasks={() => model.setTasks(true)}
          usage={() => setUsage(true)}
          history={() => setHistory(true)}
          settings={() => setAgentSettings("")}
        />
      )}
      {menu && menu.key !== CTO_TEAM && (
        <OfficeMenu
          menu={menu}
          host={menuSession?.host || ""}
          card={menuSession?.card}
          pane={menuSession?.panes || NO_PANES}
          close={() => setMenu(null)}
          chat={(key) => setChat({ key })}
          settings={setAgentSettings}
        />
      )}
    </>
  );
}

function OfficeDialogs({ model }: { model: BuildingModel }) {
  const focusedCards = useAtomValue(atoms.snapshot, (s) => s.state?.cards);
  const { chat, setChat, office, usage, setUsage, history, setHistory, agentSettings, setAgentSettings } = model;
  return (
    <>
      {chat && (
        <ChatConsole
          key={`${chat.key || "all"}:${chat.worker || ""}`}
          initial={chat.key}
          initialWorker={chat.worker}
          close={() => setChat(null)}
          title={`${office.teams.flatMap((team) => team.employees).find((agent) => agent.id === CTO_ID)?.person || "CTO"} · all sessions`}
        />
      )}
      {model.tasks && (
        <OfficeModal title="All session tasks" close={() => model.setTasks(false)}>
          <CtoTasks
            hosts={model.hosts}
            cto={ctoCard(focusedCards)}
            open={(task) => {
              model.setTasks(false);
              openTaskSession(model, task);
            }}
          />
        </OfficeModal>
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
    </>
  );
}
