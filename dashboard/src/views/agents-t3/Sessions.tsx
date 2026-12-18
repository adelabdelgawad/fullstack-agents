import { useAtomValue } from "@effect/atom-react";
import { useEffect, useState } from "react";
import { PanelLeft, Star } from "lucide-react";
import { isAdmin } from "../../account";
import { Sidebar } from "../../components/t3/agents/Sidebar";
import { nameOf, projectOf } from "../../components/t3/agents/CommandPalette.logic";
import { SharedTooltipProvider } from "../../components/t3/agents/shared-tooltip";
import { followHandoff, isRunning, needsHuman } from "../../lib/cards";
import type { Card } from "../../lib/types";
import { openCard, setFavOnly, setFleet, store, toggleFavourite } from "../../state";
import { atoms } from "../../state/atoms";
import { useInlinePanel } from "../agents/Orchestrators";
import "../../styles/t3.css";
import "./sessions.css";

const WIDE = "(min-width: 1101px)";
const narrow = () => !!window.matchMedia?.("(max-width: 900px)").matches;

/** Agents page: T3 session sidebar on the left; the shared Details panel (tabs, then the Workflow todos) beside it. */
export function Sessions({ cards, showCards }: { cards: Card[]; showCards: () => void }) {
  const [key, select] = useState("");
  const [hidden, collapse] = useState(false);
  const [wide, setWide] = useState(() => !!window.matchMedia?.(WIDE).matches);
  const openKey = useAtomValue(atoms.openKey);
  const text = useAtomValue(atoms.fleet, (f) => f.text);
  const fav = useAtomValue(atoms.favOnly);
  const live = followHandoff(cards, openKey || key, {});
  const selected = cards.find((c) => c.key === live) ?? cards.find((c) => isRunning(c) || needsHuman(c)) ?? cards[0];
  useInlinePanel(wide && !!openKey, "session-detail");
  useEffect(() => {
    if (selected) select(selected.key);
    if (selected && wide && selected.key !== store.get().openKey) openCard(selected.key, true);
  }, [selected?.key, wide]);
  useEffect(() => {
    const media = window.matchMedia?.(WIDE);
    const resize = () => {
      setWide(!!media?.matches);
      collapse(false);
    };
    media?.addEventListener?.("change", resize);
    return () => media?.removeEventListener?.("change", resize);
  }, []);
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
        <SharedTooltipProvider>
          <Sidebar
            cards={cards}
            selected={selected?.key}
            select={(card) => {
              select(card.key);
              openCard(card.key, true);
              if (narrow()) collapse(true);
            }}
            toggle={() => collapse(true)}
            search={text}
            changeSearch={(text) => setFleet({ text })}
            favouriteOnly={fav}
            toggleFavourite={() => setFavOnly(!fav)}
            showCards={showCards}
            git={go("git")}
            usage={go("info")}
          />
        </SharedTooltipProvider>
      )}
      <section aria-label="Selected session">
        <div className="session-bar">
          {hidden && (
            <button aria-label="Sessions" onClick={() => collapse(false)}>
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
          !(wide && openKey) && (
            <button className="tbtn session-empty" onClick={() => openCard(selected.key)}>
              Open {nameOf(selected)}
            </button>
          )
        )}
      </section>
    </div>
  );
}
