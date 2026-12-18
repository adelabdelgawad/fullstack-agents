import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../../state/atoms";
import { useMemo } from "react";
import type { OfficeHost } from "./model";

/** Every host the Office draws: the local host first, then the linked nodes, each with its latest state. */
export function useOfficeHosts(): OfficeHost[] {
  const node = useAtomValue(atoms.node);
  const nodes = useAtomValue(atoms.nodes);
  const nodeStates = useAtomValue(atoms.nodeStates);
  const state = useAtomValue(atoms.state);
  return useMemo<OfficeHost[]>(
    () =>
      [{ id: "", label: "Local host" }, ...nodes].map((host) => ({
        id: host.id,
        label: host.label,
        state: host.id === node ? state : (nodeStates[host.id]?.state ?? null),
        offline: host.id !== node && Boolean(nodeStates[host.id]?.offline),
      })),
    [node, nodes, nodeStates, state],
  );
}
