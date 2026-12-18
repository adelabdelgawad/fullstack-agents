import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../state/atoms";
import { createPortal } from "react-dom";
import { createContext, useContext, useState, useEffect, useRef, type ReactNode } from "react";
import { DecisionInbox } from "../views/DecisionInbox";
import { HostsButton, NodeSelect } from "./Hosts";
import { RetroButton } from "./RetroControls";
import { openNewSession } from "../terminal/HerdrOverlay";
import type { DashState } from "../lib/types";
import { setWall } from "../state";
import { Link } from "@tanstack/react-router";
import { usePage, type Page } from "../navigation";

const VIEWS: Array<[Page, string]> = [
  ["cto", "CTO"],
  ["agents", "Agents"],
  ["herdr", "Herdr"],
  ["history", "History"],
  ["office", "Office"],
  ["sessions", "Sessions"],
];

function Menu({ label, children }: { label: ReactNode; children: ReactNode }) {
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const away = (event: Event) => {
      if (ref.current && !ref.current.contains(event.target as Node)) ref.current.open = false;
    };
    document.addEventListener("pointerdown", away);
    document.addEventListener("focusin", away);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("focusin", away);
    };
  }, []);
  return (
    <details
      ref={ref}
      className="dash-menu"
      onKeyDown={(event) => {
        if (event.key === "Escape" && ref.current?.open && ref.current.contains(event.target as Node)) {
          event.stopPropagation();
          ref.current.open = false;
          ref.current.querySelector("summary")?.focus();
        }
      }}
    >
      <summary>{label}</summary>
      <div className="dash-options">{children}</div>
    </details>
  );
}

function ViewLinks({ view, state }: { view: Page; state: DashState | null }) {
  return (
    <nav aria-label="Dashboard view">
      {VIEWS.map(([key, label]) => (
        <Link
          key={key}
          id={`view-${key}`}
          to={`/${key}`}
          aria-current={key === view ? "page" : undefined}
          onClick={(event) => {
            if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            const menu = event.currentTarget.closest("details");
            if (menu) {
              menu.open = false;
              menu.querySelector("summary")?.focus();
            }
          }}
        >
          {label}
          {state && key === "agents" && <span className="viewtab-count">{state.cards.length}</span>}
          {state && key === "history" && <span className="viewtab-count">{state.history.length}</span>}
        </Link>
      ))}
    </nav>
  );
}

const HeaderTarget = createContext<HTMLDivElement | null>(null);

export function HeaderActions({ children }: { children: ReactNode }) {
  const target = useContext(HeaderTarget);
  return target ? createPortal(children, target) : children;
}

export function Layout({ actions, children }: { actions?: ReactNode; children: ReactNode }) {
  const newSession = (
    <RetroButton
      className="newsess"
      id="newsess"
      title="Open a new herdr tab and start Claude, Codex or Grok in it"
      onClick={(event) => openNewSession(event.currentTarget)}
    >
      + New session
    </RetroButton>
  );
  const [target, setTarget] = useState<HTMLDivElement | null>(null);
  const view = usePage();
  const wall = useAtomValue(atoms.wall);
  const state = useAtomValue(atoms.state);
  const offline = useAtomValue(atoms.offline);
  const host = useAtomValue(atoms.snapshot, (storeState) =>
    storeState.node ? (storeState.nodes.find((n) => n.id === storeState.node)?.label ?? storeState.node) : "",
  );
  const links = <ViewLinks view={view} state={state} />;
  const status = (
    <div className={`status${offline ? " error" : ""}`} id="meta" title={state?.repo}>
      <span className="dot" />
      {host && <span className="node-label">{host}</span>}
      {offline ? "Offline" : state ? state.repo.split("/").pop() : "Loading…"}
      {state?.locks.deploy && <span className="lock">Deploy locked</span>}
    </div>
  );
  const options = (
    <>
      <HostsButton />
      {actions}
      <button
        className="favsw"
        id="fwall"
        role="switch"
        aria-checked={wall}
        title="Wall mode: hide the sidebar, filters and feed (key w)"
        onClick={() => setWall(!wall)}
      >
        <span className="track" aria-hidden="true"></span>
        Wall mode
      </button>
    </>
  );
  return (
    <>
      <header className={view === "agents" ? "agents-menu" : view === "herdr" ? undefined : "retro-header"}>
        {view === "agents" ? (
          <Menu
            label={
              <>
                <span aria-hidden="true">☰</span>
                <span className="visually-hidden">Dashboard menu</span>
              </>
            }
          >
            {links}
            {status}
            <NodeSelect />
            <DecisionInbox />
            {newSession}
            {options}
          </Menu>
        ) : (
          <>
            <Menu label={VIEWS.find(([key]) => key === view)![1]}>{links}</Menu>
            {status}
            {view === "cto" && <div ref={setTarget} className="cto-actions" />}
            <div className="hright">
              <NodeSelect />
              {view !== "cto" && view !== "sessions" && newSession}
              {view !== "sessions" && (
                <Menu label="Options">
                  {view === "cto" && newSession}
                  {options}
                </Menu>
              )}
            </div>
          </>
        )}
      </header>
      <main id="main" className={view === "herdr" ? undefined : "retro-workspace"}>
        <HeaderTarget.Provider value={target}>{children}</HeaderTarget.Provider>
      </main>
    </>
  );
}
