import { Component, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { PaperclipHost, type HostValue } from "../../../vendor/paperclip-office/sdk";
import { OfficePage } from "../../../vendor/paperclip-office/src/ui";
import { useStore as useOfficeStore } from "../../../vendor/paperclip-office/src/adapters/store";
import type { Handoff } from "../../../vendor/paperclip-office/src/shared/office";
import type { OfficeHost } from "../office/model";
import { agentDetailOf, decisionItemOf, decisionsOf, handoffsOf, officeDataOf, respondDecision } from "./adapter";
import { DEFAULTS } from "../../../vendor/paperclip-office/src/shared/settings";
import { PREF_KEYS, type Prefs } from "../../../vendor/paperclip-office/src/shared/prefs";

class OfficeBoundary extends Component<{ children: ReactNode }, { error: string | null }> {
  state = { error: null as string | null };
  static getDerivedStateFromError(error: Error) {
    return { error: error.message };
  }
  render() {
    return this.state.error ? <div role="alert">Office could not load: {this.state.error}</div> : this.props.children;
  }
}

const initialStore = { ...useOfficeStore.getState() };

function useFloorAspect() {
  const ref = useRef<HTMLDivElement>(null);
  const [aspect, setAspect] = useState<number>();
  useEffect(() => {
    const element = ref.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      // The canvas sits in the scene box's absolute child, right of the roster.
      const scene = element.querySelector<HTMLElement>(':scope > div > div[style*="position: relative"]');
      const floor = scene?.querySelector<HTMLElement>(':scope > div[style*="position: absolute"]') || scene || element;
      const { width, height } = floor.getBoundingClientRect();
      if (!height || !width) return;
      const next = Math.round(Math.min(3, Math.max(0.8, width / height)) * 10) / 10;
      setAspect((previous) => (previous === undefined || Math.abs(next - previous) >= 0.2 - 1e-9 ? next : previous));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return { ref, aspect };
}

export function PaperclipOffice({ hosts, go }: { hosts: OfficeHost[]; go(path: string): void }) {
  const { ref, aspect } = useFloorAspect();
  const previous = useRef<Set<string> | null>(null);
  const history = useRef<Handoff[]>([]);
  const [prefs, setPrefs] = useState<Prefs>({});
  const data = useMemo(() => {
    const next = officeDataOf(hosts, [], Date.now(), aspect);
    history.current = handoffsOf(next.agents, previous.current, history.current, next.generatedAt);
    previous.current = new Set(next.agents.map((agent) => agent.id));
    return { ...next, handoffs: history.current };
  }, [hosts, aspect]);
  const entries = useMemo(() => decisionsOf(hosts), [hosts]);
  const served = useMemo(() => ({ ...data, settings: { ...data.settings, ...prefs } }), [data, prefs]);
  // The floor rebuilds whenever its layout inputs change; hold it back until the size is measured and every host
  // has answered (or timed out), so the page builds it once instead of flickering through each partial state.
  const ready = (aspect !== undefined || typeof ResizeObserver === "undefined") && hosts.every((h) => h.state || h.offline);
  const current = useRef({ data: served, entries, go, ready });
  current.current = { data: served, entries, go, ready };
  // The host identity stays fixed while its getters read the current state snapshot.
  const host = useMemo<HostValue>(
    () => ({
      get(key, params) {
        return officeGet(current.current, key, params);
      },
      // Dashboard state is already refreshed by its live connection.
      refresh: async () => {},
      async act(key, params) {
        if (key === "respondDecision") return respondDecision(current.current.entries, params);
        if (key === "setPrefs") {
          const patch = Object.fromEntries(
            PREF_KEYS.filter((key) => key in params).map((key) => [key, params[key]]),
          ) as Prefs;
          setPrefs((previous) => ({ ...previous, ...patch }));
          return { ...current.current.data.settings, ...patch };
        }
        if (key === "resetPrefs") {
          setPrefs({});
          return { ...DEFAULTS };
        }
        throw new Error(`This host does not support ${key}`);
      },
      go: (path) => current.current.go(path),
    }),
    [],
  );
  useEffect(() => () => useOfficeStore.setState(initialStore), []);
  return (
    <OfficeBoundary>
      <PaperclipHost value={host}>
        <div className="office-paperclip" ref={ref}>
          <OfficePage context={{ companyId: "fullstack-agents" }} />
        </div>
      </PaperclipHost>
    </OfficeBoundary>
  );
}

function officeGet(
  { data, entries, ready }: { data: ReturnType<typeof officeDataOf>; entries: ReturnType<typeof decisionsOf>; ready: boolean },
  key: string,
  params?: Record<string, unknown>,
) {
  if (key === "office") return ready ? data : undefined;
  if (key === "decisions") return { items: entries.map(decisionItemOf) };
  if (key === "activity") return { events: [] };
  if (key === "recognition")
    return {
      generatedAt: data.generatedAt,
      employeeOfWeek: null,
      employeeOfMonth: null,
      leaderboard: [],
      mostReliable: null,
      byDepartment: [],
    };
  if (key === "agent") {
    const agent = data.agents.find((item) => item.id === params?.agentId);
    return agent ? agentDetailOf(agent, data.agents) : undefined;
  }
  throw new Error(`Unsupported Office data: ${key}`);
}
