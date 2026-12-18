import { createBrowserHistory, useLocation } from "@tanstack/react-router";

export const history = createBrowserHistory();
export const pages = ["cto", "agents", "herdr", "history", "office", "sessions"] as const;
export type Page = (typeof pages)[number];

function page(path: string): Page {
  return pages.find((name) => path.replace(/\/$/, "").endsWith("/" + name)) ?? "agents";
}

export const currentPage = () => page(history.location.pathname);
export const usePage = () => useLocation({ select: (location) => page(location.pathname) });
export function goTo(name: Page) {
  history.push(`/next/${name}`);
}
