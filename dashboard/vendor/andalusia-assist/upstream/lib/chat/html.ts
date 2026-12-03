import type { Dictionary } from "../i18n/dictionary";

export function isHtmlBlock(className: string | undefined): boolean {
  return (className ?? "").split(/\s+/).includes("language-html");
}

export function isHtmlFile(name: string): boolean {
  return /\.html?$/i.test(name);
}

// Generated pages may load only the two CDNs the system prompt names and cannot send data anywhere.
const PREVIEW_CSP =
  '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; ' +
  "script-src 'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; " +
  "style-src 'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; " +
  "img-src data: blob:; font-src data: https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; " +
  "connect-src 'none'\">";

/** Insert the preview CSP after a leading doctype (so the page stays in standards mode), else at the start. */
export function withPreviewCsp(html: string): string {
  const doctype = /^\s*<!doctype[^>]*>/i.exec(html);
  if (!doctype) return PREVIEW_CSP + html;
  const end = doctype[0].length;
  return html.slice(0, end) + PREVIEW_CSP + html.slice(end);
}

export function htmlTitle(source: string, html: Dictionary["chat"]["html"]): string {
  const match = /<title[^>]*>([\s\S]*?)<\/title>/i.exec(source);
  return match?.[1]?.trim() || html.preview;
}

/** Source of the last closed ```html fence in a message, or null. */
export function lastHtmlBlock(text: string): string | null {
  const blocks = [...text.matchAll(/```html[^\n]*\n([\s\S]*?)\n\s*```/g)];
  return blocks.at(-1)?.[1] ?? null;
}
