import { isAdmin } from "./account";
import { useSyncExternalStore } from "react";
import { getJson, nodeUrl, postJson, setApiNode } from "./lib/api";
import { favKeys, followHandoff, needsHuman } from "./lib/cards";
import { esc } from "./lib/format";
import type { DashState, HerdrState, NodeInfo, WaitingEntry } from "./lib/types";

const ls = {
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

export type View = "cto" | "agents" | "herdr" | "history" | "office";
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
  view: View;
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
type Listener = () => void;

export function viewFromPath(path: string): View {
  const name = path.replace(/\/$/, "").split("/").pop();
  return name === "cto" || (isAdmin() && name === "herdr") || name === "history" || name === "office" ? name : "agents";
}

const initialView = viewFromPath(window.location.pathname);

let current: StoreState = {
  state: null,
  herdrData: null,
  view: initialView,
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

const listeners = new Set<Listener>();

export const store = {
  get(): StoreState {
    return current;
  },
  set(patch: Patch): void {
    const next = typeof patch === "function" ? patch(current) : patch;
    current = { ...current, ...next };
    listeners.forEach((fn) => fn());
  },
  subscribe(fn: Listener): () => void {
    listeners.add(fn);
    return () => listeners.delete(fn);
  },
};

export function useStore<T>(selector: (s: StoreState) => T): T {
  return useSyncExternalStore(store.subscribe, () => selector(store.get()));
}

let toastId = 0;

export function toast(html: string, tone = "", target?: string, session?: unknown): void {
  const id = ++toastId;
  store.set((s) => ({ toasts: [...s.toasts, { id, html, tone, target, session }] }));
  setTimeout(() => dismissToast(id), 15000);
}

export function dismissToast(id: number): void {
  store.set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));
}

export function openCtx(cardEl: HTMLElement, x: number, y: number): void {
  store.set({ ctx: { cardEl, x, y } });
}

export function closeCtx(): boolean {
  const prev = store.get().ctx;
  if (!prev) return false;
  if (document.contains(prev.cardEl)) prev.cardEl.focus();
  store.set({ ctx: null });
  return true;
}

export function openCard(key: string, keepTab = false): void {
  store.set((s) => ({ openKey: key, openRun: null, tab2: keepTab ? s.tab2 : "info" }));
  document.documentElement.classList.add("lock");
  document.documentElement.classList.toggle("split", store.get().view === "agents");
}

export function closePanel(): void {
  store.set({ openKey: null, openRun: null });
  document.documentElement.classList.remove("lock", "split");
}

export function setView(next: string, navigate = true): void {
  if (next === "herdr" && !isAdmin()) next = "agents";
  const view: View = next === "cto" || next === "herdr" || next === "history" || next === "office" ? next : "agents";
  if (navigate && window.location.pathname !== `/next/${view}`) {
    window.history.pushState(null, "", `/next/${view}`);
  }
  ls.set("view", view);
  closePanel();
  store.set({ view });
}

export function setFavOnly(on: boolean): void {
  ls.set("fav-only", on ? "1" : "0");
  store.set({ favOnly: on });
}

export function setWall(on: boolean): void {
  ls.set("wall", on ? "1" : "0");
  store.set({ wall: on });
}

export function setFleet(patch: Partial<FleetSlice>): void {
  if ("detailedCards" in patch) ls.set("detailed-cards", patch.detailedCards ? "1" : "0");
  if ("filter" in patch) ls.set("filter", String(patch.filter));
  if ("sort" in patch) ls.set("sort", String(patch.sort));
  if ("feed" in patch) ls.set("feed", patch.feed ? "1" : "0");
  if ("tilesHidden" in patch) ls.set("tiles", patch.tilesHidden ? "0" : "1");
  store.set((s) => ({ fleet: { ...s.fleet, ...patch } }));
}

export async function toggleFavourite(key: string): Promise<void> {
  const s = store.get().state;
  const c = s?.cards.find((x) => x.key === key);
  if (!s || !c) return;
  const favourite = !c.favourite;
  const cards = s.cards.map((x) => (x.key === key ? { ...x, favourite } : x));
  store.set({ state: { ...s, cards } });
  await postJson("/api/favourite", { keys: favKeys({ ...c, favourite }), on: favourite });
  await load();
}

const stateLoadedCallbacks = new Set<() => void>();

export function onStateLoaded(fn: () => void): () => void {
  stateLoadedCallbacks.add(fn);
  return () => stateLoadedCallbacks.delete(fn);
}

let uiSeen: string | null = null;
let seen: { waiting: Set<string>; still_open: Set<string> } | null = null;

function notify(data: DashState): void {
  const ids = {
    waiting: new Set(data.waiting.map((s) => s.key + s.updated)),
    still_open: new Set(data.still_open.map((s) => s.key + s.updated)),
  };
  if (seen) {
    const notifyNew = (list: WaitingEntry[], seenSet: Set<string>, fmt: (s: WaitingEntry) => [string, string]) =>
      list
        .filter((s) => !seenSet.has(s.key + s.updated))
        .forEach((s) => {
          const [html, tone] = fmt(s);
          toast(html, tone, s.card, s);
        });
    notifyNew(data.waiting, seen.waiting, (s) => [
      `<b>Needs you:</b> ${esc(s.name)}<div class="s">${esc(s.snippet.slice(-140))}</div>`,
      "",
    ]);
    notifyNew(data.still_open, seen.still_open, (s) => [`<b>Stopped:</b> ${esc(s.name)}`, "blue"]);
  }
  seen = ids;
  const n = data.cards.filter(needsHuman).length;
  document.title = n ? `(${n}) Agents` : "Agents";
}

let openPane: string | undefined;

/** Keep the open card open across a context handoff: its key vanishes when the herdr pane starts a new session. */
function followOpenCard(data: DashState): void {
  const key = store.get().openKey;
  if (!key) {
    openPane = undefined;
    return;
  }
  const card = data.cards.find((c) => c.key === key);
  if (card) {
    const lead = card.sessions[0]?.id;
    openPane = (lead && data.session_panes?.[lead]) || openPane;
    return;
  }
  const next = followHandoff(data.cards, key, data.session_panes || {}, openPane);
  if (next) store.set({ openKey: next });
}

function setNodeState(node: string, patch: NodeState): void {
  store.set((s) => ({ nodeStates: { ...s.nodeStates, [node]: patch } }));
}

/** Focus another node: the panel, toasts and herdr data of the old one go; views reload from the new one. */
export function focusNode(node: string): void {
  if (node === store.get().node) return;
  closePanel();
  closeCtx();
  setApiNode(node);
  ls.set("node", node);
  seen = null;
  openPane = undefined;
  store.set((s) => ({ node, state: s.nodeStates[node]?.state ?? null, herdrData: null }));
  void load();
}

const NODE_TIMEOUT_MS = 4000;

// Only this host's UI stamp reloads the page, whichever node is in focus: a linked host may run another release.
function reloadOnNewUi(ui: DashState["ui"]): boolean {
  if (uiSeen && ui && uiSeen !== ui) {
    location.reload();
    return true;
  }
  uiSeen = ui ?? uiSeen;
  return false;
}

async function fetchNodeState(node: string): Promise<void> {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), NODE_TIMEOUT_MS);
  try {
    const response = await fetch(nodeUrl("/api/state", node), { cache: "no-store", signal: abort.signal });
    if (!response.ok) throw new Error(String(response.status));
    const data = (await response.json()) as DashState;
    if (!node && reloadOnNewUi(data.ui)) return;
    if (node !== store.get().node) setNodeState(node, { state: data, offline: false });
  } catch {
    if (node !== store.get().node)
      setNodeState(node, { state: store.get().nodeStates[node]?.state ?? null, offline: true });
  } finally {
    clearTimeout(timer);
  }
}

/** The host links, and the state of every node not in focus; never delays the focused node's load. */
async function loadOtherNodes(): Promise<void> {
  let nodes: NodeInfo[];
  try {
    nodes = (await getJson<{ nodes: NodeInfo[] }>("/api/nodes")).nodes || [];
  } catch {
    return;
  }
  const ids = new Set(nodes.map((n) => n.id));
  store.set((s) => ({
    nodes,
    nodeStates: Object.fromEntries(Object.entries(s.nodeStates).filter(([id]) => !id || ids.has(id))),
  }));
  if (store.get().node && !ids.has(store.get().node)) return focusNode("");
  await Promise.all(["", ...ids].filter((id) => id !== store.get().node).map(fetchNodeState));
}

/** Reload the host links now (after one is added or removed). */
export function reloadNodes(): Promise<void> {
  return loadOtherNodes();
}

export async function load(): Promise<void> {
  if (isAdmin()) void loadOtherNodes();
  const node = store.get().node;
  try {
    const data = await getJson<DashState>("/api/state");
    if (node !== store.get().node) return;
    if (!node && reloadOnNewUi(data.ui)) return;
    notify(data);
    store.set({ state: data, offline: false });
    setNodeState(node, { state: data, offline: false });
    followOpenCard(data);
    stateLoadedCallbacks.forEach((fn) => fn());
    const s = store.get();
    if (s.view === "herdr" || (s.openKey && s.tab2 === "terminal")) loadHerdr();
  } catch (error) {
    if (!node && error instanceof Error && ["401", "403"].includes(error.message)) location.replace("/");
    if (node !== store.get().node) return;
    store.set({ offline: true });
    setNodeState(node, { state: store.get().state, offline: true });
  }
}

const savedNode = ls.get("node", "");
if (savedNode && isAdmin()) {
  setApiNode(savedNode);
  current = { ...current, node: savedNode };
}

let herdrLoading: Promise<void> | null = null;

export async function loadHerdr(force = false): Promise<void> {
  if (!isAdmin()) return;
  if (herdrLoading) {
    if (!force) return herdrLoading;
    await herdrLoading;
  }
  const run = getJson<HerdrState>("/api/herdr")
    .then((data) => {
      store.set({ herdrData: data });
    })
    .catch(() => {
      store.set({ herdrData: { running: false, workspaces: [], tabs: [], panes: [], focused_pane_id: null } });
    })
    .finally(() => {
      herdrLoading = null;
    });
  herdrLoading = run;
  return run;
}
