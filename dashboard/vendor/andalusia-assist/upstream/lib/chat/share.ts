import type { Dictionary } from "../i18n/dictionary";
import type { GeneralAccess } from "@/lib/types/api";

export function shareLink(origin: string, id: string): string {
  return `${origin}/artifacts/${id}`;
}

export function accessLabel(access: GeneralAccess, share: Dictionary["chat"]["share"]): string {
  return access === "org" ? share.org : share.restricted;
}
