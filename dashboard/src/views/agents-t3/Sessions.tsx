import { useAtomValue } from "@effect/atom-react";
import { useEffect, useState } from "react";
import { PanelLeft, Star } from "lucide-react";
import { isAdmin } from "../../account";
import { nameOf, projectOf } from "../../components/t3/agents/CommandPalette.logic";
import { followHandoff, isRunning, needsHuman } from "../../lib/cards";
import type { Card } from "../../lib/types";
import { openCard, store, toggleFavourite } from "../../state";
import { atoms } from "../../state/atoms";
import { useInlinePanel } from "../agents/Orchestrators";
import { AgentsSidebar, useSessionLayout } from "./AgentsSidebar";

const narrow = () => !!window.matchMedia?.("(max-width: 900px)").matches;

/** Agents page: T3 session sidebar on the left; the shared Details panel (tabs, then the Workflow todos) beside it. */
export function Sessions({ cards, showCards }: { cards: Card[]; showCards: () => void }) {
  const [key, select] = useState("");
  const { wide, toggled: hidden, toggle: collapse } = useSessionLayout();
  const openKey = useAtomValue(atoms.openKey);
  const live = followHandoff(cards, openKey || key, {});
  const selected = cards.find((c) => c.key === live) ?? cards.find((c) => isRunning(c) || needsHuman(c)) ?? cards[0];
  useInlinePanel(wide && !!openKey, "session-detail");
  useEffect(() => {
    if (selected) select(selected.key);
    if (selected && wide && selected.key !== store.get().openKey) openCard(selected.key, true);
  }, [selected?.key, wide]);
  const go = (tab: "git" | "info") => () => {
    if (selected) openCard(selected.key);
    store.set({ tab2: tab });
    if (narrow()) collapse(true);
  };
  return (
    <div
      className="session-layout"
      onKeyDown={(e) => {
        if (e.key === "Escape" && narrow() && !(e.target instanceof HTMLInputElement)) collapse(true);
      }}
    >
      {!hidden && <button className="drawer-shade" aria-label="Dismiss drawer" onClick={() => collapse(true)} />}
      {!hidden && (
        <AgentsSidebar
          cards={cards}
          selected={selected?.key}
          select={(card) => {
            select(card.key);
            openCard(card.key, true);
            if (narrow()) collapse(true);
          }}
          toggle={() => collapse(true)}
          showCards={showCards}
          git={go("git")}
          usage={go("info")}
        />
      )}
      <SelectedSession selected={selected} hidden={hidden} show={() => collapse(false)} inline={wide && !!openKey} />
    </div>
  );
}

type DetailProps = { selected?: Card; hidden: boolean; show: () => void; inline: boolean };

function SelectedSession({ selected, hidden, show, inline }: DetailProps) {
  return (
    <section aria-label="Selected session">
      <div className="session-bar">
        {hidden && (
          <button aria-label="Sessions" onClick={show}>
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
          </>
        )}
      </div>
      <div className="orc-detail session-detail" id="session-detail" />
      {!selected ? (
        <p className="session-empty">No session selected</p>
      ) : (
        !inline && (
          <button className="tbtn session-empty" onClick={() => openCard(selected.key)}>
            Open {nameOf(selected)}
          </button>
        )
      )}
    </section>
  );
}
