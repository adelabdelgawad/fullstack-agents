import { base } from "./en/common";
import { settings } from "./en/settings";
import { chat } from "./en/chat";
import { admin } from "./en/admin";
import { shell } from "./en/shell";
import { base as arBase } from "./ar/common";
import { settings as arSettings } from "./ar/settings";
import { chat as arChat } from "./ar/chat";
import { admin as arAdmin } from "./ar/admin";
import { shell as arShell } from "./ar/shell";

export const LANGUAGES = ["en", "ar"] as const;
export type Language = (typeof LANGUAGES)[number];
export const LANGUAGE_COOKIE = "aa_lang";
export const en = { ...base, settings, chat, admin, shell };
export type Dictionary = typeof en;
export const ar: Dictionary = { ...arBase, settings: arSettings, chat: arChat, admin: arAdmin, shell: arShell };

export function isLanguage(value: unknown): value is Language {
  return value === "en" || value === "ar";
}

export function dictionaryFor(language: Language): Dictionary {
  return language === "ar" ? ar : en;
}

export function directionOf(language: Language): "rtl" | "ltr" {
  return language === "ar" ? "rtl" : "ltr";
}

/** Direction of the first letter in `text`, like dir="auto"; undefined when it has no letter. */
export function textDirection(text: string): "rtl" | "ltr" | undefined {
  const first = text.match(/\p{L}/u)?.[0];
  if (!first) return undefined;
  return /[\p{Script=Arabic}\p{Script=Hebrew}]/u.test(first) ? "rtl" : "ltr";
}

export function format(template: string, vars: Record<string, string | number>): string {
  return template.replace(/\{([^{}]+)\}/g, (match, name: string) =>
    Object.hasOwn(vars, name) ? String(vars[name]) : match,
  );
}
