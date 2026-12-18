import { useAtomValue } from "@effect/atom-react";
import { useEffect, useState, type ComponentProps } from "react";
import { Sidebar } from "../../components/t3/agents/Sidebar";
import { SharedTooltipProvider } from "../../components/t3/agents/shared-tooltip";
import { setFavOnly, setFleet } from "../../state";
import { atoms } from "../../state/atoms";
import "../../styles/t3.css";
import "./sessions.css";

const WIDE = "(min-width: 1101px)";

export function useSessionLayout() {
  const [toggled, toggle] = useState(false);
  const [wide, setWide] = useState(() => !!window.matchMedia?.(WIDE).matches);
  useEffect(() => {
    const media = window.matchMedia?.(WIDE);
    const resize = () => {
      setWide(!!media?.matches);
      toggle(false);
    };
    media?.addEventListener?.("change", resize);
    return () => media?.removeEventListener?.("change", resize);
  }, []);
  return { wide, toggled, toggle };
}

type Props = Omit<ComponentProps<typeof Sidebar>, "search" | "changeSearch" | "favouriteOnly" | "toggleFavourite">;

export function AgentsSidebar(props: Props) {
  const text = useAtomValue(atoms.fleet, (f) => f.text);
  const fav = useAtomValue(atoms.favOnly);
  return (
    <SharedTooltipProvider>
      <Sidebar
        {...props}
        search={text}
        changeSearch={(text) => setFleet({ text })}
        favouriteOnly={fav}
        toggleFavourite={() => setFavOnly(!fav)}
      />
    </SharedTooltipProvider>
  );
}
