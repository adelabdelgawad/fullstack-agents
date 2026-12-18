import { adjacentGroupMembers } from "./threadGroups";
type EnvironmentThreadShell = { key: string; group?: { id: string } | null };
const EMPTY_THREADS: readonly never[] = [];
function routeThreadOnly<T extends Pick<EnvironmentThreadShell, "key">>(
  threads: readonly T[],
  routeThreadKey: string | null,
): readonly T[] {
  if (routeThreadKey === null) return EMPTY_THREADS;
  const routeThread = threads.find((thread) => thread.key === routeThreadKey);
  return routeThread === undefined ? EMPTY_THREADS : [routeThread];
}

export interface DeriveThreadListShelvesInput<T extends Pick<EnvironmentThreadShell, "key">> {
  readonly workingThreads: readonly T[];
  readonly snoozedThreads: readonly T[];
  readonly settledThreads: readonly T[];
  readonly workingShelfExpanded: boolean;
  readonly snoozedShelfExpanded: boolean;
  readonly settledShelfExpanded: boolean;
  readonly workingRouteThreadKey: string | null;
  readonly parkedRouteThreadKey: string | null;
  readonly settledLimit: number;
  readonly isListedSettled?: ((thread: T) => boolean) | undefined;
  readonly unloadedSettledCount?: number | undefined;
}

export interface DerivedThreadListShelves<T> {
  readonly listedSettledThreads: readonly T[];
  readonly visibleSettledThreads: readonly T[];
  readonly renderedSettledThreads: readonly T[];
  readonly visibleSnoozedThreads: readonly T[];
  readonly visibleWorkingThreads: readonly T[];
  readonly workingCount: number;
  readonly snoozedCount: number;
  readonly settledCount: number;
  readonly hiddenSettledCount: number;
}

export function deriveThreadListShelves<T extends Pick<EnvironmentThreadShell, "key" | "group">>(
  input: DeriveThreadListShelvesInput<T>,
): DerivedThreadListShelves<T> {
  const listedSettledThreads =
    input.isListedSettled === undefined ? input.settledThreads : input.settledThreads.filter(input.isListedSettled);
  const settledCount = input.settledThreads.length + (input.unloadedSettledCount ?? 0);
  // The limit counts threads in settled order, so a large group fills a page and loads no further.
  // Older members sort below the rows already shown, so they never push one off the page.
  const limited =
    listedSettledThreads.length > input.settledLimit
      ? listedSettledThreads.slice(0, input.settledLimit)
      : listedSettledThreads;
  const routeSettled =
    input.parkedRouteThreadKey === null || limited.some((thread) => thread.key === input.parkedRouteThreadKey)
      ? undefined
      : input.settledThreads.find((thread) => thread.key === input.parkedRouteThreadKey);
  const pagedSettled = routeSettled === undefined ? limited : [...limited, routeSettled];
  // A group's shown members list together under one heading, at its newest member's place.
  const visibleSettledThreads = adjacentGroupMembers(
    pagedSettled.length === input.settledThreads.length ? input.settledThreads : pagedSettled,
  );
  const renderedSettledThreads = input.settledShelfExpanded
    ? visibleSettledThreads
    : routeThreadOnly(visibleSettledThreads, input.parkedRouteThreadKey);
  const visibleSnoozedThreads = input.snoozedShelfExpanded
    ? input.snoozedThreads
    : routeThreadOnly(input.snoozedThreads, input.parkedRouteThreadKey);
  const visibleWorkingThreads = input.workingShelfExpanded
    ? input.workingThreads
    : routeThreadOnly(input.workingThreads, input.workingRouteThreadKey);

  return {
    listedSettledThreads,
    visibleSettledThreads,
    renderedSettledThreads,
    visibleSnoozedThreads,
    visibleWorkingThreads,
    workingCount: input.workingThreads.length,
    snoozedCount: input.snoozedThreads.length,
    settledCount,
    hiddenSettledCount: Math.max(0, settledCount - visibleSettledThreads.length),
  };
}

export type ThreadListSection = "pinned" | "active" | "working" | "snoozed" | "settled";
export function resolveThreadListSection(input: {
  readonly snoozed: boolean;
  readonly settled: boolean;
  readonly pinned: boolean;
  readonly working?: boolean | undefined;
}): ThreadListSection {
  if (input.snoozed) return "snoozed";
  if (input.settled) return "settled";
  if (input.pinned) return "pinned";
  if (input.working) return "working";
  return "active";
}
function pushToSection<T>(
  section: ThreadListSection,
  thread: T,
  pinned: T[],
  active: T[],
  working: T[],
  snoozed: T[],
  settled: T[],
): void {
  switch (section) {
    case "pinned":
      pinned.push(thread);
      break;
    case "active":
      active.push(thread);
      break;
    case "working":
      working.push(thread);
      break;
    case "snoozed":
      snoozed.push(thread);
      break;
    case "settled":
      settled.push(thread);
      break;
  }
}

export function partitionSidebarThreads<T extends { waiting: boolean; running: boolean; done: boolean }>(
  visibleThreads: readonly T[],
) {
  const pinned: T[] = [];
  const active: T[] = [];
  const working: T[] = [];
  const snoozed: T[] = [];
  const settled: T[] = [];

  for (const thread of visibleThreads) {
    const section = resolveThreadListSection({
      snoozed: false,
      pinned: false,
      settled: thread.done,
      working: thread.running || thread.waiting,
    });
    pushToSection(section, thread, pinned, active, working, snoozed, settled);
  }
  return { activeThreads: active, workingThreads: working, settledThreads: settled };
}
