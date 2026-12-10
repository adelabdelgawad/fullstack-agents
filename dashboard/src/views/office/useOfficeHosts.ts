import { useMemo } from "react";
import { useStore } from "../../store";
import type { OfficeHost } from "./model";

/** Every host the Office draws: the local host first, then the linked nodes, each with its latest state. */
export function useOfficeHosts(): OfficeHost[] {
  const node = useStore((s) => s.node);
  const nodes = useStore((s) => s.nodes);
  const nodeStates = useStore((s) => s.nodeStates);
  const state = useStore((s) => s.state);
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
