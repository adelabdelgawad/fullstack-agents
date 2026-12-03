import type { Dictionary } from "@/lib/i18n/dictionary";
export interface HighlightPart {
  text: string;
  match: boolean;
}

export function highlight(text: string, query: string): HighlightPart[] {
  const needle = query.trim().toLowerCase();
  const haystack = text.toLowerCase();
  if (needle === "" || haystack.length !== text.length) return [{ text, match: false }];
  const parts: HighlightPart[] = [];
  let from = 0;
  for (let at = haystack.indexOf(needle); at !== -1; at = haystack.indexOf(needle, from)) {
    if (at > from) parts.push({ text: text.slice(from, at), match: false });
    parts.push({ text: text.slice(at, at + needle.length), match: true });
    from = at + needle.length;
  }
  if (from < text.length) parts.push({ text: text.slice(from), match: false });
  return parts.length > 0 ? parts : [{ text, match: false }];
}

function dayNumber(date: Date): number {
  return Math.floor(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86_400_000);
}

export function relativeAge(iso: string, now: Date, search: Dictionary["shell"]["search"]): string {
  const updated = new Date(iso);
  if (Number.isNaN(updated.getTime())) return search.older;
  const days = dayNumber(now) - dayNumber(updated);
  if (days <= 0) return search.today;
  if (days === 1) return search.yesterday;
  if (days <= 7) return search.pastWeek;
  if (days <= 30) return search.pastMonth;
  if (days <= 365) return search.pastYear;
  return search.older;
}

const RELATIVE = new Intl.RelativeTimeFormat("en", { numeric: "always" });
const MEDIUM_DATE = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium" });

export function relativeTime(iso: string, now: Date, search: Dictionary["shell"]["search"]): string {
  const then = new Date(iso);
  if (Number.isNaN(then.getTime())) return "";
  const minutes = Math.floor((now.getTime() - then.getTime()) / 60_000);
  if (minutes < 1) return search.justNow;
  if (minutes < 60) return RELATIVE.format(-minutes, "minute");
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return RELATIVE.format(-hours, "hour");
  const days = Math.floor(hours / 24);
  if (days < 30) return RELATIVE.format(-days, "day");
  return MEDIUM_DATE.format(then);
}
