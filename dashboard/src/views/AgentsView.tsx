import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../state/atoms";
import { useState } from "react";
import { PanelLeft } from "lucide-react";
import { Sessions } from "./agents-t3/Sessions";
import { RetroButton } from "../components/RetroControls";
import { fleetCompare, fleetMatches } from "../lib/cards";
import { closePanel, setFavOnly, setFleet } from "../state";
import { FleetOptions } from "./agents/FleetToolbar";
import { Orchestrators } from "./agents/Orchestrators";

export function AgentsActions() {
  const state = useAtomValue(atoms.state);
  const favouriteOnly = useAtomValue(atoms.favOnly);
  const detailed = useAtomValue(atoms.snapshot, (value) => value.fleet.detailedCards);
  const feed = useAtomValue(atoms.snapshot, (value) => value.fleet.feed);
  const favouriteCount = state
    ? `Favourites only (${state.cards.filter((card) => card.favourite).length})`
    : "Favourites only";
  return (
    <>
      <FleetOptions />
      <RetroButton
        className="favsw"
        role="switch"
        aria-checked={!!detailed}
        onClick={() => setFleet({ detailedCards: !detailed })}
      >
        <span className="track" aria-hidden="true" />
        Detailed cards
      </RetroButton>
      <RetroButton
        className="favsw"
        id="favsw"
        role="switch"
        aria-checked={favouriteOnly}
        onClick={() => setFavOnly(!favouriteOnly)}
      >
        <span className="track" aria-hidden="true"></span>
        {favouriteCount}
      </RetroButton>
      <RetroButton
        className="tbtn"
        id="ffeed"
        aria-pressed={feed}
        title="Show or hide the activity feed"
        onClick={() => setFleet({ feed: !feed })}
      >
        Activity
      </RetroButton>
    </>
  );
}

export function AgentsView() {
  const openKey = useAtomValue(atoms.openKey);
  const [grid, setGrid] = useState(false);
  const node = useAtomValue(atoms.node);
  const wall = useAtomValue(atoms.wall);
  const state = useAtomValue(atoms.state);
  const favouriteOnly = useAtomValue(atoms.favOnly);
  const fleet = useAtomValue(atoms.fleet);
  if (!state) return null;
  const pool = favouriteOnly ? state.cards.filter((card) => card.favourite) : state.cards;
  const cards = pool
    .filter((card) => fleetMatches(card, fleet))
    .sort((left, right) => fleetCompare(left, right, fleet));
  if (wall) return <Orchestrators cards={cards} />;
  if (grid || openKey)
    return (
      <>
        <button
          className="tbtn back-sessions"
          onClick={() => {
            closePanel();
            setGrid(false);
          }}
        >
          <PanelLeft size={15} aria-hidden="true" />
          Sessions
        </button>
        <Orchestrators cards={cards} />
      </>
    );
  return <Sessions key={node} cards={cards} repo={state.repo} showCards={() => setGrid(true)} />;
}
