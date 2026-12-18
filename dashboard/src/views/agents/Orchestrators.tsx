import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../../state/atoms";
import { RetroButton, RetroCard } from "../../components/RetroControls";
import { useEffect, useState } from "react";
import { isRunning, isStale, needsHuman } from "../../lib/cards";
import { modelFamily, modelShort } from "../../lib/format";
import type { Card } from "../../lib/types";
import { closePanel, openCard } from "../../state";
import { WorkQueue } from "./WorkQueue";
import { Activity } from "./Activity";
import { FleetTiles } from "./FleetTiles";
import { OrcCard, orcPlan, orcState, orcWorkers } from "./OrcCard";

const MODELS = [
  ["opus", "Opus"],
  ["sonnet", "Sonnet"],
  ["haiku", "Haiku"],
  ["fable", "Fable"],
  ["gpt", "Codex"],
  ["grok", "Grok"],
];

function savedCollapsed(): boolean {
  try {
    return localStorage.getItem("fsa-orc-collapsed") !== "0";
  } catch {
    return true;
  }
}

function SidebarRow({ card }: { card: Card }) {
  const openKey = useAtomValue(atoms.openKey);
  const status = orcState(card),
    plan = orcPlan(card),
    workers = orcWorkers(card),
    usage = card.usage || {};
  const sub = `${plan ? `${plan.done}/${plan.total} plan` : "no plan"}${workers.total ? ` · ${workers.done}/${workers.total} workers` : ""}`;
  return (
    <RetroButton
      className={`orc-row${openKey === card.key ? " sel" : ""} st-${status.key}`}
      aria-label={card.title}
      data-orc={card.key}
      aria-current={openKey === card.key}
      title={`${card.title} — ${status.label} — ${sub}`}
      onClick={() => openCard(card.key, true)}
    >
      <span className="dot" aria-hidden="true" />
      <b>{card.title}</b>
      {usage.model && (
        <span className={`mchip m-${modelFamily(String(usage.model))}`} title={String(usage.model)}>
          {modelShort(String(usage.model))}
        </span>
      )}
      {usage.compactions ? <span className="cbadge">{usage.compactions}×</span> : null}
    </RetroButton>
  );
}

function Sidebar({ cards }: { cards: Card[] }) {
  const openKey = useAtomValue(atoms.openKey);
  const [collapsed, setCollapsed] = useState(savedCollapsed);
  const count = (key: string) => cards.filter((card) => orcState(card).key === key).length;
  const toggle = () => {
    const value = !collapsed;
    setCollapsed(value);
    try {
      localStorage.setItem("fsa-orc-collapsed", value ? "1" : "0");
    } catch {}
  };
  return (
    <nav className={`orc-side${collapsed ? " collapsed" : ""}`} aria-label="Orchestrators">
      <RetroCard className="orc-nav-surface">
        <div className="orc-side-head">
          <span>Orchestrators</span>
          <span className="fcount">{cards.length}</span>
          <RetroButton
            className="tbtn orc-collapse"
            id="orc-collapse"
            aria-label={`${collapsed ? "Expand" : "Collapse"} orchestrator list`}
            aria-expanded={!collapsed}
            onClick={toggle}
          >
            {collapsed ? "›" : "‹"}
          </RetroButton>
        </div>
        <RetroButton
          className={`orc-row orc-all${openKey ? "" : " sel"}`}
          data-orc=""
          aria-current={!openKey}
          title={`${count("running")} running · ${count("waiting")} waiting · ${count("stale")} stale`}
          onClick={closePanel}
        >
          <b>All orchestrators</b>
          <span className="orc-row-sub">
            {count("running")} running · {count("waiting")} waiting · {count("stale")} stale
          </span>
        </RetroButton>
        {cards.map((card) => (
          <SidebarRow card={card} key={card.key} />
        ))}
      </RetroCard>
    </nav>
  );
}

function Legend() {
  return (
    <div className="legend" aria-label="Legend">
      <span>Square colour is the model:</span>
      {MODELS.map(([key, label]) => (
        <span key={key}>
          <span className={`sq m-${key}`} />
          {label}
        </span>
      ))}
      <span>
        <span className="sq m-other running" />
        running
      </span>
      <span>
        <span className="sq m-other done" />
        done
      </span>
      <span>
        <span className="sq failed" />
        failed
      </span>
      <span>Context bar: green &lt; 80%, amber &lt; 90%, red above · N× = compactions</span>
    </div>
  );
}

/** Moves the shared Details panel (#panel) into the slot with id `slotId` while `inline` holds. */
export function useInlinePanel(inline: boolean, slotId = "orc-detail"): void {
  useEffect(() => {
    const panel = document.getElementById("panel");
    const slot = document.getElementById(slotId);
    if (panel && inline && slot && panel.parentNode !== slot) slot.appendChild(panel);
    if (panel && !inline && panel.parentNode !== document.body) document.body.appendChild(panel);
    return () => {
      if (panel && panel.parentNode !== document.body) document.body.appendChild(panel);
    };
  }, [inline, slotId]);
}

export function Orchestrators({ cards }: { cards: Card[] }) {
  const detailed = useAtomValue(atoms.snapshot, (state) => state.fleet.detailedCards || state.wall);
  const feed = useAtomValue(atoms.snapshot, (state) => state.fleet.feed);
  const openKey = useAtomValue(atoms.openKey);
  const inline = !!openKey && typeof matchMedia === "function" && matchMedia("(min-width: 1101px)").matches;
  useInlinePanel(inline);
  return (
    <>
      <div id="fleet-top">
        <FleetTiles />
      </div>
      <div
        className={`orc-shell${detailed ? "" : " queue-shell"}${feed && !inline ? " with-feed" : ""}${inline ? " inline-detail" : ""}`}
      >
        {detailed && (
          <div id="orc-side-wrap">
            <Sidebar cards={cards} />
          </div>
        )}
        <div className="orc-main">
          <div id="orc-cards">
            {!detailed ? (
              <WorkQueue cards={cards} />
            ) : (
              <div className="orc-grid">
                {cards.length ? (
                  cards.map((card) => <OrcCard card={card} key={card.key} />)
                ) : (
                  <div className="none">No orchestrators match.</div>
                )}
              </div>
            )}
          </div>
        </div>
        {inline ? (
          <div className="orc-detail" id="orc-detail" />
        ) : (
          <div id="feed-wrap">
            <Activity />
          </div>
        )}
      </div>
      {detailed && (
        <div id="orc-legend">
          <details>
            <summary>Model and status key</summary>
            <Legend />
          </details>
        </div>
      )}
    </>
  );
}

export { isRunning, isStale, needsHuman };
