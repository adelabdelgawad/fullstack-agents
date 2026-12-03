import type { ConversationDto, FeedbackDto, GroupDto, LinkResolution } from "../upstream/lib/types/api";

export const unavailable = () => ({ ok: false as const, message: "Not available in the dashboard" });
export type DeleteResult = ReturnType<typeof unavailable> | { ok: true };
export type ConversationPatch = { title?: string; groupId?: string | null; projectId?: string | null; pinned?: boolean };
export type CreateOptions = { incognito?: boolean; projectId?: string };
export type ConversationResult = ReturnType<typeof unavailable> | { ok: true; conversation: ConversationDto };
export type CreateConversationResult = ConversationResult;
export type GroupResult = ReturnType<typeof unavailable> | { ok: true; group: GroupDto };

export async function resolveLink(_url: string): Promise<LinkResolution> { return { status: "none" }; }
export async function createConversation(_model: string, _options?: CreateOptions): Promise<ConversationResult> { return unavailable(); }
export async function updateConversation(_id: string, _patch: ConversationPatch): Promise<ConversationResult> { return unavailable(); }
export async function selectBranch(_id: string, _leafMessageId: string): Promise<ConversationResult> { return unavailable(); }
export async function deleteConversation(_id: string): Promise<DeleteResult> { return unavailable(); }
export async function createGroup(_name: string): Promise<GroupResult> { return unavailable(); }
export async function renameGroup(_id: string, _name: string): Promise<GroupResult> { return unavailable(); }
export async function deleteGroup(_id: string): Promise<DeleteResult> { return unavailable(); }
export async function setFeedback(_id: string, _rating: FeedbackDto["rating"], _comment?: string): Promise<ReturnType<typeof unavailable> | { ok: true; feedback: FeedbackDto }> { return unavailable(); }
export async function clearFeedback(_id: string): Promise<ReturnType<typeof unavailable> | { ok: true; feedback?: undefined }> { return unavailable(); }
