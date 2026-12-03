"use server";

import { getDictionary } from "@/lib/i18n/server";
import type { Dictionary } from "@/lib/i18n/dictionary";
import { ApiError } from "@/lib/api/errors";
import { backendFetch } from "@/lib/api/server";
import type { ArtifactAccessDto, ArtifactDto, GeneralAccess } from "@/lib/types/api";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MAX_USERNAME_LENGTH = 100;

export type ArtifactResult = { ok: true; artifact: ArtifactDto } | { ok: false; message: string };
export type AccessResult = { ok: true; access: ArtifactAccessDto } | { ok: false; message: string };
export type RemoveResult = { ok: true } | { ok: false; message: string };

function failure(error: unknown, fallback: string): { ok: false; message: string } {
  return { ok: false, message: error instanceof ApiError ? error.message : fallback };
}

async function accessCall(
  id: string,
  path: string,
  init: { method?: string; json?: unknown },
  fallback: string,
  artifactActions: Dictionary["chat"]["artifactActions"],
): Promise<AccessResult> {
  if (typeof id !== "string" || !UUID.test(id)) return failure(null, artifactActions.badId);
  try {
    const access = await backendFetch<ArtifactAccessDto>(`/artifacts/${id}${path}`, init);
    return { ok: true, access };
  } catch (error) {
    return failure(error, fallback);
  }
}

export async function createArtifact(messageId: string, html: string): Promise<ArtifactResult> {
  const t = await getDictionary();
  if (typeof messageId !== "string" || !UUID.test(messageId)) return failure(null, t.chat.artifactActions.badId);
  if (typeof html !== "string" || html === "") return { ok: false, message: t.chat.artifactActions.nothing };
  try {
    const artifact = await backendFetch<ArtifactDto>("/artifacts", {
      method: "POST",
      json: { messageId, html },
    });
    return { ok: true, artifact };
  } catch (error) {
    return failure(error, t.chat.artifactActions.prepare);
  }
}

export async function getAccess(id: string): Promise<AccessResult> {
  const t = await getDictionary();
  return accessCall(id, "/access", {}, t.chat.artifactActions.load, t.chat.artifactActions);
}

export async function setGeneralAccess(id: string, value: GeneralAccess): Promise<AccessResult> {
  const t = await getDictionary();
  if (value !== "restricted" && value !== "org") return { ok: false, message: t.chat.artifactActions.choose };
  return accessCall(id, "/access", { method: "PUT", json: { generalAccess: value } }, t.chat.artifactActions.access, t.chat.artifactActions);
}

export async function addPerson(id: string, username: string): Promise<AccessResult> {
  const t = await getDictionary();
  const name = typeof username === "string" ? username.trim() : "";
  if (name === "" || name.length > MAX_USERNAME_LENGTH) return { ok: false, message: t.chat.artifactActions.username };
  return accessCall(id, "/grants", { method: "POST", json: { username: name } }, t.chat.artifactActions.add, t.chat.artifactActions);
}

export async function removePerson(id: string, username: string): Promise<RemoveResult> {
  const t = await getDictionary();
  if (typeof id !== "string" || !UUID.test(id)) return failure(null, t.chat.artifactActions.badId);
  if (typeof username !== "string" || username === "" || username.length > MAX_USERNAME_LENGTH) {
    return { ok: false, message: t.chat.artifactActions.username };
  }
  try {
    await backendFetch<void>(`/artifacts/${id}/grants/${encodeURIComponent(username)}`, { method: "DELETE" });
    return { ok: true };
  } catch (error) {
    return failure(error, t.chat.artifactActions.remove);
  }
}
