import { RetroButton } from "../components/RetroControls";
import { fleetCompare, fleetMatches } from "../lib/cards";
import { setFavOnly, setFleet, useStore } from "../store";
import { FleetOptions } from "./agents/FleetToolbar";
import { Orchestrators } from "./agents/Orchestrators";

export function AgentsActions() {
  const state = useStore((value) => value.state);
  const favouriteOnly = useStore((value) => value.favOnly);
  const detailed = useStore((value) => value.fleet.detailedCards);
  const feed = useStore((value) => value.fleet.feed);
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
  const state = useStore((value) => value.state);
  const favouriteOnly = useStore((value) => value.favOnly);
  const fleet = useStore((value) => value.fleet);
  if (!state) return null;
  const pool = favouriteOnly ? state.cards.filter((card) => card.favourite) : state.cards;
  const cards = pool
    .filter((card) => fleetMatches(card, fleet))
    .sort((left, right) => fleetCompare(left, right, fleet));
  return <Orchestrators cards={cards} />;
}
