"use server";

import { getDictionary, setLanguageCookie } from "@/lib/i18n/server";
import { revalidatePath } from "next/cache";
import { isLanguage } from "@/lib/i18n/dictionary";
import { cookies } from "next/headers";
import { ApiError } from "@/lib/api/errors";
import { backendFetch } from "@/lib/api/server";
import { isMicrosoftAuthorizeUrl } from "@/lib/connectors/callback";
import type { MemoryDto, MemoryItemDto, PromptDto, SettingsDto, UserConnectorDto } from "@/lib/types/api";
import { memoryText } from "@/lib/settings/memory";

export type SaveResult = { ok: true; settings: SettingsDto } | { ok: false; message: string };
export type DeleteResult = { ok: true } | { ok: false; message: string };
export type MemoryResult = { ok: true; memory: MemoryDto } | { ok: false; message: string };
export type EditMemoryResult = { ok: true; item: MemoryItemDto } | { ok: false; message: string };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const THEME_COOKIE = "aa_theme";
const ONE_YEAR = 60 * 60 * 24 * 365;
const THEMES: readonly string[] = ["light", "dark", "system"];

function failure(error: unknown, fallback: string): { ok: false; message: string } {
  return { ok: false, message: error instanceof ApiError ? error.message : fallback };
}

type PromptInput = Pick<PromptDto, "title" | "body"> & { shared?: boolean };
type PromptResult = { ok: true; item: PromptDto } | { ok: false; message: string };

export async function listPrompts(search: string = ""): Promise<
  { ok: true; items: PromptDto[]; total: number } | { ok: false; message: string }
> {
  const t = await getDictionary();
  try {
    const page = await backendFetch<{ items: PromptDto[]; total: number }>(`/chat/prompts?search=${encodeURIComponent(search)}`);
    return { ok: true, ...page };
  } catch (error) {
    return failure(error, t.settings.actions.promptsCouldNotBeLoadedTryAgain);
  }
}

export async function createPrompt(input: PromptInput): Promise<PromptResult> {
  const t = await getDictionary();
  try {
    const item = await backendFetch<PromptDto>("/chat/prompts", { method: "POST", json: input });
    return { ok: true, item };
  } catch (error) {
    return failure(error, t.settings.actions.yourPromptWasNotSavedTryAgain);
  }
}

export async function updatePrompt(id: string, input: Partial<PromptInput>): Promise<PromptResult> {
  const t = await getDictionary();
  if (!UUID.test(id)) return failure(null, t.settings.actions.thatItemCouldNotBeFoundReloadThe);
  try {
    const item = await backendFetch<PromptDto>(`/chat/prompts/${id}`, { method: "PATCH", json: input });
    return { ok: true, item };
  } catch (error) {
    return failure(error, t.settings.actions.yourPromptWasNotSavedTryAgain);
  }
}

export async function deletePrompt(id: string): Promise<DeleteResult> {
  const t = await getDictionary();
  if (!UUID.test(id)) return failure(null, t.settings.actions.thatItemCouldNotBeFoundReloadThe);
  try {
    await backendFetch<void>(`/chat/prompts/${id}`, { method: "DELETE" });
    return { ok: true };
  } catch (error) {
    return failure(error, t.settings.actions.yourPromptWasNotDeletedTryAgain);
  }
}

export async function saveSettings(settings: SettingsDto): Promise<SaveResult> {
  const t = await getDictionary();
  if (!isLanguage(settings.language)) {
    return { ok: false, message: t.settings.actions.chooseEnglishOrArabicForTheLanguage };
  }
  if (!THEMES.includes(settings.theme)) {
    return { ok: false, message: t.settings.actions.thatThemeIsNotValid };
  }
  try {
    const saved = await backendFetch<SettingsDto>("/me/settings", {
      method: "PUT",
      json: settings,
    });
    (await cookies()).set(THEME_COOKIE, saved.theme, {
      sameSite: "lax",
      maxAge: ONE_YEAR,
      path: "/",
    });
    await setLanguageCookie(saved.language);
    return { ok: true, settings: saved };
  } catch (error) {
    return failure(error, t.settings.actions.yourSettingsWereNotSavedTryAgain);
  }
}

export type ConnectorResult =
  | { ok: true; item: UserConnectorDto }
  | { ok: false; message: string };

const ID = /^[0-9a-fA-F-]{36}$/;

export async function enableConnector(id: string): Promise<ConnectorResult> {
  const t = await getDictionary();
  if (!ID.test(id)) return { ok: false, message: t.settings.actions.thatChangeIsNotValid };
  try {
    const item = await backendFetch<UserConnectorDto>(`/connectors/${id}/enable`, {
      method: "POST",
    });
    revalidatePath("/", "layout");
    return { ok: true, item };
  } catch (error) {
    return failure(error, t.settings.actions.theConnectorWasNotEnabledTryAgain);
  }
}

export type ConnectStartResult =
  | { ok: true; authorizeUrl: string }
  | { ok: false; message: string };

export async function setConnectorActive(id: string, active: boolean): Promise<
  { ok: true; connector: UserConnectorDto } | { ok: false; message: string }
> {
  const t = await getDictionary();
  if (!ID.test(id) || typeof active !== "boolean") return { ok: false, message: t.settings.actions.thatChangeIsNotValid };
  try {
    const connector = await backendFetch<UserConnectorDto>(`/connectors/${id}`, {
      method: "PATCH", json: { active },
    });
    return { ok: true, connector };
  } catch (error) {
    return failure(error, t.settings.actions.theConnectorWasNotUpdatedTryAgain);
  }
}

export async function startConnect(id: string): Promise<ConnectStartResult> {
  const t = await getDictionary();
  if (!ID.test(id)) return { ok: false, message: t.settings.actions.thatChangeIsNotValid };
  try {
    const body = await backendFetch<{ authorizeUrl?: unknown }>(`/connectors/${id}/oauth/start`, {
      method: "POST",
    });
    if (!isMicrosoftAuthorizeUrl(body.authorizeUrl)) {
      return { ok: false, message: t.settings.actions.signInFailedTryAgain };
    }
    return { ok: true, authorizeUrl: body.authorizeUrl };
  } catch (error) {
    if (error instanceof ApiError && error.code === "sign_in_unavailable") {
      return { ok: false, message: t.settings.actions.microsoftSignInIsNotSetUpYet };
    }
    return failure(error, t.settings.actions.signInFailedTryAgain);
  }
}

export async function disconnectConnector(id: string): Promise<DeleteResult> {
  const t = await getDictionary();
  if (!ID.test(id)) return { ok: false, message: t.settings.actions.thatChangeIsNotValid };
  try {
    await backendFetch<void>(`/connectors/${id}`, { method: "DELETE" });
    revalidatePath("/", "layout");
    return { ok: true };
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return { ok: true };
    return failure(error, t.settings.actions.theConnectorWasNotDisconnectedTryAgain);
  }
}

export async function resetConnectorGrants(id: string): Promise<DeleteResult> {
  const t = await getDictionary();
  if (!ID.test(id)) return { ok: false, message: t.settings.actions.thatChangeIsNotValid };
  try {
    await backendFetch<void>(`/connectors/${id}/grants`, { method: "DELETE" });
    return { ok: true };
  } catch (error) {
    return failure(error, t.settings.actions.permissionsWereNotResetTryAgain);
  }
}

export async function deleteAllChats(): Promise<DeleteResult> {
  const t = await getDictionary();
  try {
    await backendFetch<void>("/chat/conversations", { method: "DELETE" });
    return { ok: true };
  } catch (error) {
    return failure(error, t.settings.actions.yourChatsWereNotDeletedTryAgain);
  }
}

export async function setMemoryEnabled(enabled: boolean): Promise<MemoryResult> {
  const t = await getDictionary();
  if (typeof enabled !== "boolean") return failure(null, t.settings.actions.thatMemorySettingIsNotValid);
  try {
    const memory = await backendFetch<MemoryDto>("/me/memory", { method: "PATCH", json: { enabled } });
    return { ok: true, memory };
  } catch (error) {
    return failure(error, t.settings.actions.yourMemorySettingWasNotSavedTryAgain);
  }
}

export async function editMemory(id: string, text: string): Promise<EditMemoryResult> {
  const t = await getDictionary();
  if (typeof id !== "string" || !UUID.test(id)) return failure(null, t.settings.actions.thatItemCouldNotBeFoundReloadThe);
  if (typeof text !== "string") return failure(null, t.settings.actions.aMemoryMustBe1To500Characters);
  const valid = memoryText(text, t.settings.memory);
  if (!valid.ok) return valid;
  try {
    const item = await backendFetch<MemoryItemDto>(`/me/memory/items/${id}`, {
      method: "PATCH", json: { text: valid.text },
    });
    return { ok: true, item };
  } catch (error) {
    return failure(error, t.settings.actions.yourMemoryWasNotSavedTryAgain);
  }
}

export async function deleteMemory(id: string): Promise<DeleteResult> {
  const t = await getDictionary();
  if (typeof id !== "string" || !UUID.test(id)) return failure(null, t.settings.actions.thatItemCouldNotBeFoundReloadThe);
  try {
    await backendFetch<void>(`/me/memory/items/${id}`, { method: "DELETE" });
    return { ok: true };
  } catch (error) {
    return failure(error, t.settings.actions.yourMemoryWasNotDeletedTryAgain);
  }
}

export async function deleteAllMemory(): Promise<DeleteResult> {
  const t = await getDictionary();
  try {
    await backendFetch<void>("/me/memory", { method: "DELETE" });
    return { ok: true };
  } catch (error) {
    return failure(error, t.settings.actions.yourMemoryWasNotDeletedTryAgain);
  }
}
