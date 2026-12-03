import { useEffect, useState } from "react";

export interface DirectoryPerson {
  username: string;
  email: string | null;
  displayName: string;
  exists?: boolean;
}

export type Search =
  | { state: "idle" }
  | { state: "loading" }
  | { state: "error" }
  | { state: "done"; items: DirectoryPerson[]; term: string };

const DEFAULT_DEBOUNCE_MS = 250;
const MIN_CHARS = 2;

export function useDirectorySearch(path: string, query: string, debounceMs = DEFAULT_DEBOUNCE_MS) {
  const [search, setSearch] = useState<Search>({ state: "idle" });
  const [attempt, setAttempt] = useState(0);
  const term = query.trim();

  useEffect(() => {
    if (term.length < MIN_CHARS) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setSearch({ state: "loading" });
      try {
        const response = await fetch(`${path}?q=${encodeURIComponent(term)}`, {
          headers: { accept: "application/json" },
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("search failed");
        const body = (await response.json()) as { items: DirectoryPerson[] };
        setSearch({ state: "done", items: body.items, term });
      } catch {
        if (!controller.signal.aborted) setSearch({ state: "error" });
      }
    }, debounceMs);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [path, term, attempt, debounceMs]);

  // Results for an older term are never shown, so a fast pick cannot act on them.
  const stale = search.state === "done" && search.term !== term;
  const shown: Search =
    term.length < MIN_CHARS ? { state: "idle" } : stale ? { state: "loading" } : search;
  return { search: shown, retry: () => setAttempt((n) => n + 1) };
}
