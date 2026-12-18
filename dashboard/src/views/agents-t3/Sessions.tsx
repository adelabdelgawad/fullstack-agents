import { useAtomValue } from "@effect/atom-react";
import { useEffect, useState } from "react";
import { PanelLeft, PanelRight, Star, LayoutGrid, GitBranch, Terminal } from "lucide-react";
import { isAdmin } from "../../account";
import { Sidebar } from "../../components/t3/agents/Sidebar";
import { branchOf, nameOf, projectOf } from "../../components/t3/agents/CommandPalette.logic";
import { SharedTooltipProvider } from "../../components/t3/agents/shared-tooltip";
import { ThreadDetailsCard } from "../../components/t3/agents/ThreadDetailsCard";
import { ThreadDetailsSection } from "../../components/t3/ThreadDetailsSection";
import { activeStep, followHandoff, gitBadge, isRunning, needsHuman } from "../../lib/cards";
import { ago } from "../../lib/format";
import { effectiveStatus, sessionTodos } from "../../lib/taskStatus";
import type { Card } from "../../lib/types";
import { taskStatusLabel } from "../../panel/TaskList";
import { openCard, setFavOnly, setFleet, toggleFavourite } from "../../state";
import { atoms } from "../../state/atoms";
import { CardTerminal } from "../../terminal/CardTerminal";
import { CardActivity } from "../agents/Activity";
import { orcState } from "../agents/OrcCard";
import { Workers, WorkerSquares } from "../agents/Workers";
import { Changes } from "../sessions/Details";
import "../../styles/t3.css";
import "./sessions.css";

type Task = { title: string; status: string; waiting_on?: string; parent?: string; note?: string };
function Tasks({ card }: { card: Card }) {
  const plans = card.sessions.flatMap((session) => {
    const plan = sessionTodos(session);
    return plan && Object.keys(plan).length ? [{ session, plan }] : [];
  });
  return (
    <ThreadDetailsCard>
      <ThreadDetailsSection title="Tasks" headingId="agent-tasks">
        {!plans.length && <p>No tracked tasks for this session.</p>}
        {plans.map(({ session, plan }) => {
          if (plan.error)
            return (
              <p key={session.id} role="alert">
                {String(plan.error)}
              </p>
            );
          const items: Task[] = plan.items ?? [];
          const counted = items.filter((t) => !t.parent && !["canceled", "skipped"].includes(t.status));
          const total = plan.total ?? counted.length;
          const done = plan.completed ?? counted.filter((t) => t.status === "done").length;
          return (
            <div key={session.id} className="agent-plan">
              <strong>{plan.title || session.name}</strong>
              <div>
                {done}/{total} done
              </div>
              <progress aria-label="Completed tasks" max={total || 1} value={done} />
              {items.map((task, i) => (
                <div key={i} className="agent-task" data-status={effectiveStatus(task)} title={task.note}>
                  <small>{taskStatusLabel(effectiveStatus(task))}</small>
                  {task.title}
                  {task.waiting_on && <div>{task.waiting_on}</div>}
                </div>
              ))}
            </div>
          );
        })}
      </ThreadDetailsSection>
    </ThreadDetailsCard>
  );
}

function Information({ card, git, toggleGit }: { card: Card; git: boolean; toggleGit: () => void }) {
  const [consoleOpen, setConsoleOpen] = useState(false);
  const lead =
    card.now.find((s) => s.state === "working") ?? card.sessions.find((s) => s.state === "working") ?? card.sessions[0];
  const questions = new Set(card.needs_you);
  for (const s of [...card.sessions, ...card.now]) {
    if (s.question) questions.add(s.question);
    if (s.state === "waiting" && s.need) questions.add(s.need);
    const blockers = sessionTodos(s)?.session_state;
    for (const b of [...(blockers?.questions ?? []), ...(blockers?.external ?? []), ...(blockers?.workers ?? [])])
      questions.add(b.text || b.why || (b.engine ? `Waiting for ${b.engine} capacity` : `${b.row} · ${b.owner}`));
  }
  const status = orcState(card);
  return (
    <div className="agent-info" aria-label="Session information" role="region">
      <h2>{nameOf(card)}</h2>
      <div className="agent-meta">
        {lead?.engine && lead.engine + " · "}
        {status.key === "running" ? "Working" : status.label} ·{" "}
        {ago((lead?.action_running && lead.action_at) || card.updated)}
      </div>
      <p>{(lead?.action_running && lead.action) || activeStep(card)?.text}</p>
      {[...questions].map((q) => (
        <p key={q} className="question">
          {q}
        </p>
      ))}
      <h3>Git</h3>
      <button className="agent-link" onClick={toggleGit} aria-expanded={git}>
        <GitBranch size={15} />
        {branchOf(card) || "No branch"} · Changes {card.tree ? gitBadge(card) : ""}
      </button>
      {card.worktree && <p>{card.worktree}</p>}
      {git && <Changes cardKey={card.key} revision={String(card.tree?.head ?? "")} />}
      {isAdmin() && (
        <>
          <h3>
            <button className="agent-link" aria-expanded={consoleOpen} onClick={() => setConsoleOpen(!consoleOpen)}>
              <Terminal size={15} />
              Console
            </button>
          </h3>
          {consoleOpen && <CardTerminal card={card} />}
        </>
      )}
      <h3 id="agent-usage">Lineage and usage</h3>
      <WorkerSquares card={card} />
      <div className="agent-table">
        <Workers card={card} />
      </div>
      <h3>Activity</h3>
      <CardActivity card={card} />
    </div>
  );
}

export function Sessions({ cards, showCards }: { cards: Card[]; showCards: () => void }) {
  const [key, select] = useState("");
  const [hidden, collapse] = useState(false);
  const [tasks, setTasks] = useState(() => !window.matchMedia?.("(max-width: 900px)").matches);
  const [git, setGit] = useState(false);
  const text = useAtomValue(atoms.fleet, (f) => f.text);
  const fav = useAtomValue(atoms.favOnly);
  const live = followHandoff(cards, key, {});
  const selected = cards.find((c) => c.key === live) ?? cards.find((c) => isRunning(c) || needsHuman(c)) ?? cards[0];
  useEffect(() => {
    if (selected) select(selected.key);
  }, [selected?.key]);
  useEffect(() => {
    const media = window.matchMedia?.("(max-width: 900px)");
    const resize = () => {
      setTasks(!media.matches);
      collapse(false);
    };
    media?.addEventListener?.("change", resize);
    return () => media?.removeEventListener?.("change", resize);
  }, []);
  const narrow = () => window.matchMedia?.("(max-width: 900px)").matches;
  const closeNav = () => {
    if (narrow()) collapse(true);
  };
  const toggleGit = () => {
    setGit(!git);
    closeNav();
  };
  return (
    <div
      className="session-layout"
      onKeyDown={(e) => {
        if (e.key === "Escape" && narrow() && !(e.target instanceof HTMLInputElement)) {
          collapse(true);
          setTasks(false);
        }
      }}
    >
      {(!hidden || tasks) && (
        <button
          className="drawer-shade"
          aria-label="Dismiss drawer"
          onClick={() => {
            collapse(true);
            setTasks(false);
          }}
        />
      )}
      {!hidden && (
        <SharedTooltipProvider>
          <Sidebar
            cards={cards}
            selected={selected?.key}
            select={(card) => {
              select(card.key);
              setGit(false);
              closeNav();
            }}
            toggle={() => collapse(true)}
            search={text}
            changeSearch={(text) => setFleet({ text })}
            favouriteOnly={fav}
            toggleFavourite={() => setFavOnly(!fav)}
            showCards={showCards}
            git={toggleGit}
            usage={() => {
              closeNav();
              document.getElementById("agent-usage")?.scrollIntoView({ block: "center" });
            }}
          />
        </SharedTooltipProvider>
      )}
      <section aria-label="Selected session">
        <div className="session-bar">
          {hidden && (
            <button
              aria-label="Sessions"
              onClick={() => {
                collapse(false);
                if (narrow()) setTasks(false);
              }}
            >
              <PanelLeft size={16} />
            </button>
          )}
          {selected && (
            <>
              <span>{projectOf(selected) || "No project"} /</span>
              <strong>{nameOf(selected)}</strong>
              {isAdmin() && (
                <button
                  aria-label="Favourite session"
                  aria-pressed={!!selected.favourite}
                  onClick={() => void toggleFavourite(selected.key)}
                >
                  <Star size={15} fill={selected.favourite ? "currentColor" : "none"} />
                </button>
              )}
              <button data-orc={selected.key} title="Card details" onClick={() => openCard(selected.key)}>
                <LayoutGrid size={15} />
              </button>
              <button
                aria-label="Tasks"
                aria-expanded={tasks}
                onClick={() => {
                  closeNav();
                  setTasks(!tasks);
                }}
              >
                <PanelRight size={16} />
              </button>
            </>
          )}
        </div>
        {selected ? (
          <Information key={selected.key} card={selected} git={git} toggleGit={toggleGit} />
        ) : (
          <p>No session selected</p>
        )}
      </section>
      {tasks && selected && <Tasks key={selected.key} card={selected} />}
    </div>
  );
}
