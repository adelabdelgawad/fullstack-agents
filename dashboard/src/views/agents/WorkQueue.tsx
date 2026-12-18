import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../../state/atoms";
import { isAdmin } from "../../account";
import { ago, modelShort } from "../../lib/format";
import { lastPara, toolLine } from "../../lib/markup";
import type { Card } from "../../lib/types";
import { openCard, openCtx, store } from "../../state";
import { orcPlan, orcState, orcWorkers } from "./OrcCard";
import "../../styles/queue.css";

function QueueRow({ card }: { card: Card }) {
  const selected = useAtomValue(atoms.snapshot, (s) => s.openKey === card.key);
  const panes = useAtomValue(atoms.snapshot, (s) => s.state?.session_panes);
  const state = orcState(card);
  const waiting = state.key === "waiting";
  const current = card.now.find((s) => s.question || s.state === "waiting") || card.now[0];
  const lead = card.sessions[0];
  const plan = orcPlan(card);
  const workers = orcWorkers(card);
  const activity =
    current && (current.question || current.need || lastPara(current.said) || toolLine(current) || current.ask);
  const task = plan && plan.done < plan.total ? plan.title : "";
  const message = (waiting && activity) || task || activity || plan?.title || card.label;
  const mapped = card.sessions.some((s) => panes?.[s.id]) || card.now.some((s) => panes?.[s.id]);
  const model = card.usage?.model || lead?.model;
  return (
    <article
      className={`card queue-row q-${state.key}`}
      data-key={card.key}
      data-sid={lead?.id}
      aria-label={card.title}
    >
      <button data-orc={card.key} className="queue-info" aria-expanded={selected} onClick={() => openCard(card.key)}>
        <span className="queue-state">{waiting ? "Needs you" : state.key === "stale" ? "Stale" : state.label}</span>
        <span className="queue-work">
          <strong className="feature" title={card.title}>
            {card.title}
          </strong>
          {message && <span title={message}>{message}</span>}
        </span>
        <span className="queue-facts">
          <b>{[model && modelShort(String(model)), card.tree?.branch || lead?.branch].filter(Boolean).join(" · ")}</b>
          <span>
            {[
              plan && `${plan.done}/${plan.total} tasks`,
              workers.running ? `${workers.running} workers active` : "",
              workers.failed ? `${workers.failed} failed` : "",
              ago(card.updated),
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </span>
      </button>
      <div className="queue-actions">
        <button className="tbtn" onClick={() => openCard(card.key)}>
          Details
        </button>
        {isAdmin() && (
          <button
            className="tbtn queue-terminal"
            onClick={() => {
              store.set({ tab2: waiting && !mapped ? "info" : "terminal" });
              openCard(card.key, true);
            }}
          >
            {waiting ? (mapped ? "Respond" : "Review") : "Terminal"}
          </button>
        )}
        <button
          className="tbtn"
          aria-haspopup="menu"
          aria-label={`Actions for ${card.title}`}
          onClick={(event) => {
            event.stopPropagation();
            const button = event.currentTarget;
            const rect = button.getBoundingClientRect();
            openCtx(button.closest("article")!, rect.left, rect.bottom);
          }}
        >
          •••
        </button>
      </div>
    </article>
  );
}

export function WorkQueue({ cards }: { cards: Card[] }) {
  return (
    <section className="work-queue" aria-label="Agent sessions">
      {cards.length ? cards.map((card) => <QueueRow key={card.key} card={card} />) : <p>No sessions match.</p>}
    </section>
  );
}
