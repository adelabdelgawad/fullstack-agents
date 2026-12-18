import { isAdmin } from "../../account";
import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../../state/atoms";
import { useEffect, useState } from "react";
import { Folder, LayoutGrid, PanelLeft, PanelRight, Search, Star, ListTodo } from "lucide-react";
import { activeStep, followHandoff, needsHuman } from "../../lib/cards";
import { ago } from "../../lib/format";
import { effectiveStatus, sessionTodos } from "../../lib/taskStatus";
import type { Card } from "../../lib/types";
import { taskStatusLabel } from "../../panel/TaskList";
import { openCard, setFavOnly, setFleet, toggleFavourite } from "../../state";
import { orcState } from "../agents/OrcCard";
import { Thread, useConversation } from "../office/ChatConsole";
import "./sessions.css";

const nameOf = (c: Card) => c.title || c.label || c.sessions[0]?.name || c.key;
const project = (path: string) => path.split("/").filter(Boolean).pop() || path;
type Row = { title: string; status: string; waiting_on?: string };
type Blocker = { text?: string; why?: string; row?: string; owner?: string; engine?: string };

function Work({ card }: { card: Card }) {
  const state = orcState(card);
  const current = card.now.find((s) => s.state === "working") ?? card.sessions.find((s) => s.state === "working");
  const action = (current?.action_running && current.action) || activeStep(card)?.text;
  const since = current?.action_running ? current.action_at : undefined;
  const tasks: Row[] = [];
  const questions = new Set<string>(card.needs_you);
  for (const s of [...card.sessions, ...card.now]) {
    if (s.question) questions.add(s.question);
    if (s.state === "waiting" && s.need) questions.add(s.need);
  }
  for (const session of card.sessions) {
    const ledger = sessionTodos(session);
    if (!ledger || ledger.error) continue;
    for (const task of ledger.items ?? []) if (!["done", "canceled", "skipped"].includes(task.status)) tasks.push(task);
    const blockers = ledger.session_state;
    for (const item of [
      ...(blockers?.questions ?? []),
      ...(blockers?.workers ?? []),
      ...(blockers?.external ?? []),
    ] as Blocker[]) {
      questions.add(
        item.text || item.why || (item.engine ? `Waiting for ${item.engine} capacity` : `${item.row} · ${item.owner}`),
      );
    }
  }
  return (
    <footer aria-label="Session work">
      <div role="status">
        <i data-status={state.key} />
        {state.key === "running" ? "Working" : state.label}
        {since ? ` · ${ago(since)}` : current ? ` · updated ${ago(current.updated || card.updated)} ago` : ""}
        {action && <span> · {action}</span>}
      </div>
      <div className="work-items">
        {[...questions].map((q) => (
          <div className="question" key={q}>
            {q}
          </div>
        ))}
        {tasks.map((task, i) => (
          <div key={i}>
            <small>{taskStatusLabel(effectiveStatus(task))}</small> {task.title} {task.waiting_on}
          </div>
        ))}
        {!tasks.length && !questions.size && <small>No open tasks or questions</small>}
      </div>
      <small>
        <ListTodo size={14} />
        {tasks.length} open · {questions.size} waiting
      </small>
    </footer>
  );
}

function Conversation({ card }: { card: Card }) {
  const lead = card.sessions[0];
  const messages = useConversation(lead?.id);
  const recent = lead?.said_full || lead?.said;
  const fallback: typeof messages = [];
  if (lead?.ask) fallback.push({ role: "user", text: lead.ask, at: 0 });
  if (recent) fallback.push({ role: "assistant", text: recent, at: 1 });
  return <Thread messages={messages.length ? messages : fallback} working="" />;
}

export function Sessions({ cards, repo, showCards }: { cards: Card[]; repo: string; showCards: () => void }) {
  const [key, select] = useState("");
  const [hidden, collapse] = useState(false);
  const text = useAtomValue(atoms.fleet, (fleet) => fleet.text);
  const fav = useAtomValue(atoms.favOnly);
  const live = followHandoff(cards, key, {});
  const selected = cards.find((c) => c.key === live) ?? cards[0];
  const selectedKey = selected?.key;
  useEffect(() => {
    if (selectedKey) select(selectedKey);
  }, [selectedKey]);
  const groups = new Map<string, Card[]>();
  for (const card of cards) {
    const path = card.repo || repo;
    if (!groups.has(path)) groups.set(path, []);
    groups.get(path)!.push(card);
  }
  const toggle = (
    <button aria-label="Sessions" aria-expanded={!hidden} onClick={() => collapse(!hidden)}>
      <PanelLeft size={16} />
    </button>
  );
  return (
    <div className="session-layout">
      {!hidden && (
        <nav aria-label="Sessions">
          <div className="session-bar">
            Sessions
            <button onClick={showCards}>
              <LayoutGrid size={14} />
              Cards
            </button>
            {toggle}
          </div>
          <div className="session-search">
            <Search size={14} />
            <input
              type="search"
              aria-label="Search sessions"
              placeholder="Search sessions"
              value={text}
              onChange={(e) => setFleet({ text: e.target.value })}
            />
            <button title="Favourites only" aria-pressed={fav} onClick={() => setFavOnly(!fav)}>
              <Star size={15} fill={fav ? "currentColor" : "none"} />
            </button>
          </div>
          <div className="session-list">
            {[...groups].map(([path, rows]) => (
              <details key={path} open>
                <summary title={path}>
                  <Folder size={15} />
                  {project(path)}
                </summary>
                {rows.map((card) => {
                  const status = orcState(card);
                  return (
                    <div className="session-row" key={card.key}>
                      <button
                        aria-current={card === selected}
                        onClick={() => {
                          select(card.key);
                          if (window.matchMedia?.("(max-width: 700px)").matches) collapse(true);
                        }}
                      >
                        <strong>{nameOf(card)}</strong>
                        <small>
                          {card.sessions[0]?.engine || "Session"} ·{" "}
                          {card.tree?.branch || card.sessions[0]?.branch || card.phase}
                        </small>
                        <small>
                          <i data-status={status.key} />
                          {needsHuman(card) ? <b>Needs you</b> : status.label}
                          {card.fresh && <b>New</b>}
                          <time>{ago(card.updated)}</time>
                        </small>
                      </button>
                      {isAdmin() && (
                        <button
                          aria-label={`Favourite ${nameOf(card)}`}
                          aria-pressed={!!card.favourite}
                          onClick={() => void toggleFavourite(card.key)}
                        >
                          <Star size={14} fill={card.favourite ? "currentColor" : "none"} />
                        </button>
                      )}
                    </div>
                  );
                })}
              </details>
            ))}
            {!cards.length && <p>No matching sessions</p>}
          </div>
        </nav>
      )}
      <section aria-label="Selected session">
        <div className="session-bar">
          {hidden && toggle}
          {selected && (
            <>
              <span>{project(selected.repo || repo)} /</span>
              <strong>{nameOf(selected)}</strong>
              <button
                style={{ marginInlineStart: "auto" }}
                data-orc={selected.key}
                title="Card details"
                onClick={() => openCard(selected.key)}
              >
                <PanelRight size={16} />
              </button>
            </>
          )}
        </div>
        {selected ? (
          <>
            <Conversation key={selected.sessions[0]?.id || selected.key} card={selected} />
            <Work key={selected.key} card={selected} />
          </>
        ) : (
          <p>No session selected</p>
        )}
      </section>
    </div>
  );
}
