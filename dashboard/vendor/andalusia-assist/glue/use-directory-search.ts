export interface DirectoryPerson { username: string; email: string | null; displayName: string; exists?: boolean }
export type Search = { state: "idle" } | { state: "loading" } | { state: "error" } | { state: "done"; items: DirectoryPerson[]; term: string };
export function useDirectorySearch(_path: string, query: string, _debounceMs = 250): { search: Search; retry: () => void } {
  return { search: { state: "done", items: [], term: query.trim() }, retry: () => {} };
}
