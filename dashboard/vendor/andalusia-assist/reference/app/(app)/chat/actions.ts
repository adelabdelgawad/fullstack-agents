"use server";

import { getDictionary } from "@/lib/i18n/server";
import { ApiError } from "@/lib/api/errors";
import { backendFetch } from "@/lib/api/server";
import type { ConversationDto, FeedbackDto, GroupDto, LinkResolution } from "@/lib/types/api";

export async function resolveLink(url: string): Promise<LinkResolution> {
  if (typeof url !== "string" || url.length > 2048) return { status: "none" };
  try {
    return await backendFetch<LinkResolution>("/links/resolve", { method: "POST", json: { url } });
  } catch {
    return { status: "none" };
  }
}

const MAX_MODEL_LENGTH = 200;
const MAX_TITLE_LENGTH = 200;
const MAX_GROUP_NAME_LENGTH = 80;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export type CreateConversationResult =
  | { ok: true; conversation: ConversationDto }
  | { ok: false; message: string };

export type ConversationPatch = {
  title?: string;
  groupId?: string | null;
  projectId?: string | null;
  pinned?: boolean;
};
export type CreateOptions = { incognito?: boolean; projectId?: string };
export type ConversationResult = CreateConversationResult;
export type GroupResult = { ok: true; group: GroupDto } | { ok: false; message: string };
export type DeleteResult = { ok: true } | { ok: false; message: string };

export async function setFeedback(id: string, rating: FeedbackDto["rating"], comment?: string) {
  const t = await getDictionary();
  if (typeof id !== "string" || !UUID.test(id)) return failure(null, t.chat.actions.badId);
  if (!["up", "down"].includes(rating) || (comment !== undefined && (typeof comment !== "string" || comment.length > 2000))) {
    return { ok: false, message: t.chat.actions.rating } as const;
  }
  try {
    const feedback = await backendFetch<FeedbackDto>(`/chat/messages/${id}/feedback`, {
      method: "PUT", json: { rating, comment },
    });
    return { ok: true, feedback } as const;
  } catch (error) {
    return failure(error, t.chat.actions.feedbackSave);
  }
}

export async function clearFeedback(id: string): Promise<DeleteResult> {
  const t = await getDictionary();
  if (typeof id !== "string" || !UUID.test(id)) return failure(null, t.chat.actions.badId);
  try {
    await backendFetch<void>(`/chat/messages/${id}/feedback`, { method: "DELETE" });
    return { ok: true };
  } catch (error) {
    return failure(error, t.chat.actions.feedbackClear);
  }
}

function failure(error: unknown, fallback: string): { ok: false; message: string } {
  return { ok: false, message: error instanceof ApiError ? error.message : fallback };
}

function validName(name: string, max: number): string | null {
  const trimmed = name.trim();
  return trimmed === "" || trimmed.length > max ? null : trimmed;
}

export async function createConversation(
  model: string,
  { incognito = false, projectId }: CreateOptions = {},
): Promise<CreateConversationResult> {
  const t = await getDictionary();
  const trimmed = model.trim();
  if (trimmed === "" || trimmed.length > MAX_MODEL_LENGTH) {
    return { ok: false, message: t.chat.actions.model };
  }
  if (projectId !== undefined && (typeof projectId !== "string" || !UUID.test(projectId))) return failure(null, t.chat.actions.badId);
  try {
    const conversation = await backendFetch<ConversationDto>("/chat/conversations", {
      method: "POST",
      json: { model: trimmed, incognito, ...(projectId ? { projectId } : {}) },
    });
    return { ok: true, conversation };
  } catch (error) {
    return failure(error, t.chat.actions.start);
  }
}

export async function updateConversation(
  id: string,
  patch: ConversationPatch,
): Promise<ConversationResult> {
  const t = await getDictionary();
  if (typeof id !== "string" || !UUID.test(id)) return failure(null, t.chat.actions.badId);
  const body: ConversationPatch = {};
  if (patch.title !== undefined) {
    if (typeof patch.title !== "string") return { ok: false, message: t.chat.actions.title };
    const title = validName(patch.title, MAX_TITLE_LENGTH);
    if (title === null) return { ok: false, message: t.chat.actions.title };
    body.title = title;
  }
  if (patch.groupId !== undefined) {
    if (patch.groupId !== null && (typeof patch.groupId !== "string" || !UUID.test(patch.groupId))) {
      return failure(null, t.chat.actions.badId);
    }
    body.groupId = patch.groupId;
  }
  if (patch.projectId !== undefined) {
    if (patch.projectId !== null && (typeof patch.projectId !== "string" || !UUID.test(patch.projectId))) {
      return failure(null, t.chat.actions.badId);
    }
    body.projectId = patch.projectId;
  }
  if (patch.pinned !== undefined) {
    if (typeof patch.pinned !== "boolean") return { ok: false, message: t.chat.actions.nothing };
    body.pinned = patch.pinned;
  }
  if (Object.keys(body).length === 0) return { ok: false, message: t.chat.actions.nothing };
  try {
    const conversation = await backendFetch<ConversationDto>(`/chat/conversations/${id}`, {
      method: "PATCH",
      json: body,
    });
    return { ok: true, conversation };
  } catch (error) {
    return failure(error, t.chat.actions.update);
  }
}

export async function selectBranch(id: string, leafMessageId: string): Promise<ConversationResult> {
  const t = await getDictionary();
  if (!UUID.test(id) || typeof leafMessageId !== "string" || !UUID.test(leafMessageId)) return failure(null, t.chat.actions.badId);
  try {
    const conversation = await backendFetch<ConversationDto>(`/chat/conversations/${id}`, {
      method: "PATCH",
      json: { leafMessageId },
    });
    return { ok: true, conversation };
  } catch (error) {
    return failure(error, t.chat.actions.version);
  }
}

export async function deleteConversation(id: string): Promise<DeleteResult> {
  const t = await getDictionary();
  if (!UUID.test(id)) return failure(null, t.chat.actions.badId);
  try {
    await backendFetch<void>(`/chat/conversations/${id}`, { method: "DELETE" });
    return { ok: true };
  } catch (error) {
    return failure(error, t.chat.actions.delete);
  }
}

export async function createGroup(name: string): Promise<GroupResult> {
  const t = await getDictionary();
  const trimmed = validName(name, MAX_GROUP_NAME_LENGTH);
  if (trimmed === null) return { ok: false, message: t.chat.actions.groupName };
  try {
    const group = await backendFetch<GroupDto>("/chat/groups", {
      method: "POST",
      json: { name: trimmed },
    });
    return { ok: true, group };
  } catch (error) {
    return failure(error, t.chat.actions.groupCreate);
  }
}

export async function renameGroup(id: string, name: string): Promise<GroupResult> {
  const t = await getDictionary();
  if (!UUID.test(id)) return failure(null, t.chat.actions.badId);
  const trimmed = validName(name, MAX_GROUP_NAME_LENGTH);
  if (trimmed === null) return { ok: false, message: t.chat.actions.groupName };
  try {
    const group = await backendFetch<GroupDto>(`/chat/groups/${id}`, {
      method: "PATCH",
      json: { name: trimmed },
    });
    return { ok: true, group };
  } catch (error) {
    return failure(error, t.chat.actions.groupRename);
  }
}

export async function deleteGroup(id: string): Promise<DeleteResult> {
  const t = await getDictionary();
  if (!UUID.test(id)) return failure(null, t.chat.actions.badId);
  try {
    await backendFetch<void>(`/chat/groups/${id}`, { method: "DELETE" });
    return { ok: true };
  } catch (error) {
    return failure(error, t.chat.actions.groupDelete);
  }
}
