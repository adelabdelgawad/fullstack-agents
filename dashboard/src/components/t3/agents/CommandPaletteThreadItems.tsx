import type { Card } from "../../../lib/types";
import { buildThreadActionItems } from "./CommandPalette.logic";

type ThreadActions = {
  readonly threads: Card[];
  readonly runThread: (thread: Card) => void;
};

function useThreadActionItems(input: ThreadActions) {
  const { threads, runThread } = input;
  return buildThreadActionItems({
    threads,
    runThread,
  });
}

export function useCommandPaletteThreadItems(input: ThreadActions) {
  const { threads, runThread } = input;
  const threadItems = useThreadActionItems({ threads, runThread });
  return { threadItems };
}
export type ThreadItem = ReturnType<typeof useCommandPaletteThreadItems>["threadItems"][number];
