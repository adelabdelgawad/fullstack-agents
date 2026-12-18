import * as Atom from "effect/reactivity/Atom";
import * as AtomRegistry from "effect/reactivity/AtomRegistry";
import type { DashState, HerdrState, NodeInfo } from "../lib/types";

export const ls = {
  get(key: string, fallback: string): string {
    try {
      const v = localStorage.getItem(`fsa-${key}`);
      return v === null ? fallback : v;
    } catch {
      return fallback;
    }
  },
  set(key: string, value: string): void {
    try {
      localStorage.setItem(`fsa-${key}`, value);
    } catch {
      /* storage unavailable */
    }
  },
};

export type Tab2 = "info" | "git" | "history" | "terminal";

export interface FleetSlice {
  filter: string;
  sort: string;
  text: string;
  feed: boolean;
  detailedCards?: boolean;
  tilesHidden: boolean;
  tpm: number[];
}

export interface Toast {
  id: number;
  html: string;
  tone: string;
  target?: string;
  session?: unknown;
}

export interface CtxState {
  cardEl: HTMLElement;
  x: number;
  y: number;
}

export interface StoreState {
  state: DashState | null;
  herdrData: HerdrState | null;
  favOnly: boolean;
  wall: boolean;
  fleet: FleetSlice;
  openKey: string | null;
  openRun: string | null;
  tab2: Tab2;
  offline: boolean;
  toasts: Toast[];
  ctx: CtxState | null;
  /** The focused dashboard node: "" this host, else a linked host's id. Every view and call follows it. */
  node: string;
  /** The linked hosts (never their tokens). */
  nodes: NodeInfo[];
  /** The last state of every node, focused or not, for the Office's one building per host. */
  nodeStates: Record<string, NodeState>;
}

export interface NodeState {
  state: DashState | null;
  offline: boolean;
}

type Patch = Partial<StoreState> | ((s: StoreState) => Partial<StoreState>);

const initial: StoreState = {
  state: null,
  herdrData: null,
  favOnly: ls.get("fav-only", "0") === "1",
  wall: ls.get("wall", "0") === "1",
  fleet: {
    filter: ls.get("filter", "all"),
    sort: ls.get("sort", "priority"),
    detailedCards: ls.get("detailed-cards", "0") === "1",
    text: "",
    feed: ls.get("feed", "0") === "1",
    tilesHidden: ls.get("tiles", "0") === "0",
    tpm: [],
  },
  openKey: null,
  openRun: null,
  tab2: "info",
  offline: false,
  toasts: [],
  ctx: null,
  node: "",
  nodes: [],
  nodeStates: {},
};

// Publish multi-field actions as one snapshot so readers never observe a partial patch.
export const registry = AtomRegistry.make();
const snapshot = Atom.keepAlive(Atom.make(initial));
export const atoms = {
  snapshot,
  state: Atom.map(snapshot, (s) => s.state),
  herdrData: Atom.map(snapshot, (s) => s.herdrData),
  favOnly: Atom.map(snapshot, (s) => s.favOnly),
  wall: Atom.map(snapshot, (s) => s.wall),
  fleet: Atom.map(snapshot, (s) => s.fleet),
  openKey: Atom.map(snapshot, (s) => s.openKey),
  openRun: Atom.map(snapshot, (s) => s.openRun),
  tab2: Atom.map(snapshot, (s) => s.tab2),
  offline: Atom.map(snapshot, (s) => s.offline),
  toasts: Atom.map(snapshot, (s) => s.toasts),
  ctx: Atom.map(snapshot, (s) => s.ctx),
  node: Atom.map(snapshot, (s) => s.node),
  nodes: Atom.map(snapshot, (s) => s.nodes),
  nodeStates: Atom.map(snapshot, (s) => s.nodeStates),
};

export const store = {
  get: () => registry.get(snapshot),
  set(patch: Patch): void {
    const current = registry.get(snapshot);
    registry.set(snapshot, { ...current, ...(typeof patch === "function" ? patch(current) : patch) });
  },
};
