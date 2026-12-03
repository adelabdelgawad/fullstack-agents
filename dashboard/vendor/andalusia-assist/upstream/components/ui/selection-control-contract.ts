export const SELECTION_MAX_VISIBLE_OPTIONS = 7;

// Seven 2rem options plus the standard 0.5rem list/viewport padding.
export const SELECTION_OPTIONS_VIEWPORT_CLASSNAME =
  "max-h-[calc(14rem+0.5rem)] overflow-y-auto";

/** Narrows a caller-ordered option list without applying relevance sorting. */
export function stableCommandFilter(
  value: string,
  search: string,
  keywords?: string[],
): number {
  const needle = search.trim().toLocaleLowerCase();
  if (!needle) return 1;
  const haystack = [value, ...(keywords ?? [])].join(" ").toLocaleLowerCase();
  return haystack.includes(needle) ? 1 : 0;
}

/** Moves selected options to the top, keeping the caller's order inside each part. */
export function orderSelectedFirst<T extends { value: string }>(
  options: T[],
  selected: ReadonlySet<string>,
): T[] {
  if (selected.size === 0) return options;
  return [
    ...options.filter((option) => selected.has(option.value)),
    ...options.filter((option) => !selected.has(option.value)),
  ];
}
