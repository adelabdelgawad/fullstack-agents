import type { Dictionary } from "../i18n/dictionary";
import { isErrorEnvelope } from "../api/errors";
import type { Approval, ApprovalDecision, ResumeEvent, SourceDto } from "../types/api";
import { parseSseFrames, type SseFrame } from "./sse";

export interface StreamHandlers {
  onResume: (event: ResumeEvent) => void;
  onDropped: () => void;
  onStart: (userMessageId: string) => void;
  onSources: (sources: SourceDto[]) => void;
  onDelta: (text: string) => void;
  onTitle: (title: string) => void;
  onStatus: (state: string, label?: string) => void;
  onApproval: (approval: Approval) => void;
  onApprovalClosed: (id: string) => void;
  onSummary: (throughMessageId: string) => void;
  onDone: (assistantMessageId: string, usagePercent: number | null) => void;
  onError: (message: string, code?: string, unavailable?: boolean) => void;
  onStopped: () => void;
}

export interface MessageBody {
  webSearch?: boolean;
  knowledge?: boolean;
  content: string;
  model?: string;
  effort?: string;
  skill?: string;
  attachmentIds?: string[];
  parentId?: string | null;
}

export interface RetryBody {
  webSearch?: boolean;
  knowledge?: boolean;
  model?: string;
  effort?: string;
}

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

function parseData(frame: SseFrame): Record<string, unknown> | null {
  try {
    const value: unknown = JSON.parse(frame.data);
    return typeof value === "object" && value !== null
      ? (value as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

function toApproval(data: Record<string, unknown>): Approval | null {
  if (typeof data.id !== "string" || data.id === "") return null;
  if (typeof data.tool !== "string" || data.tool === "") return null;
  return {
    id: data.id,
    connectorId: typeof data.connectorId === "string" ? data.connectorId : "",
    connectorName: typeof data.connectorName === "string" ? data.connectorName : "",
    tool: data.tool,
    input: data.input,
    description: typeof data.description === "string" ? data.description : "",
  };
}

function dispatchApproval(frame: SseFrame, data: Record<string, unknown>, handlers: StreamHandlers) {
  if (frame.event === "approval") {
    const approval = toApproval(data);
    if (approval) handlers.onApproval(approval);
  } else if (typeof data.id === "string" && data.id !== "") {
    handlers.onApprovalClosed(data.id);
  }
}

function isSource(value: unknown): value is SourceDto {
  if (typeof value !== "object" || value === null) return false;
  const source = value as Record<string, unknown>;
  return typeof source.index === "number" && Number.isFinite(source.index)
    && typeof source.documentName === "string" && typeof source.collectionName === "string"
    && (source.documentId === null || typeof source.documentId === "string");
}

/** Returns true once a terminal event (done or error) was dispatched. */
export function dispatch(frame: SseFrame, handlers: StreamHandlers, stream: Dictionary["chat"]["stream"]): boolean {
  const data = parseData(frame);
  if (!data) return false;
  if (frame.event === "resume" && typeof data.userMessageId === "string"
    && typeof data.startedAt === "string" && typeof data.elapsedMs === "number"
    && typeof data.text === "string" && typeof data.steps === "number"
    && Array.isArray(data.sources)) {
    handlers.onResume({
      userMessageId: data.userMessageId, startedAt: data.startedAt,
      elapsedMs: data.elapsedMs, text: data.text, steps: data.steps,
      status: typeof data.status === "string" ? data.status : null,
      label: typeof data.label === "string" ? data.label : null,
      sources: data.sources.filter(isSource),
      summarizedThrough: typeof data.summarizedThrough === "string" ? data.summarizedThrough : null,
      approval: typeof data.approval === "object" && data.approval !== null
        ? toApproval(data.approval as Record<string, unknown>) : null,
    });
  } else if (frame.event === "start" && typeof data.userMessageId === "string") {
    handlers.onStart(data.userMessageId);
  } else if (frame.event === "sources" && Array.isArray(data.sources)) {
    handlers.onSources(data.sources.filter(isSource));
  } else if (frame.event === "delta" && typeof data.text === "string") {
    handlers.onDelta(data.text);
  } else if (frame.event === "title" && typeof data.title === "string") {
    handlers.onTitle(data.title);
  } else if (frame.event === "status" && typeof data.state === "string") {
    handlers.onStatus(data.state, typeof data.label === "string" ? data.label : undefined);
  } else if (frame.event === "approval" || frame.event === "approval_closed") {
    dispatchApproval(frame, data, handlers);
  } else if (frame.event === "summary" && typeof data.throughMessageId === "string") {
    handlers.onSummary(data.throughMessageId);
  } else if (frame.event === "done") {
    handlers.onDone(
      typeof data.assistantMessageId === "string" ? data.assistantMessageId : "",
      typeof data.usagePercent === "number" ? data.usagePercent : null,
    );
    return true;
  } else if (frame.event === "error") {
    handlers.onError(
      typeof data.message === "string" ? data.message : stream.fallback,
      typeof data.code === "string" ? data.code : undefined,
    );
    return true;
  }
  return false;
}

async function readEnvelope(response: Response): Promise<{ message: string; code: string } | null> {
  try {
    const body: unknown = await response.json();
    if (isErrorEnvelope(body)) return body.error;
  } catch {
    // body is not JSON: the caller picks its fallback text
  }
  return null;
}

export async function envelopeMessage(response: Response): Promise<string | null> {
  return (await readEnvelope(response))?.message ?? null;
}

async function readFrames(
  body: ReadableStream<Uint8Array>,
  handlers: StreamHandlers,
  stream: Dictionary["chat"]["stream"],
): Promise<boolean> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return false;
    buffer += decoder.decode(value, { stream: true });
    const parsed = parseSseFrames(buffer);
    buffer = parsed.rest;
    for (const frame of parsed.frames) {
      if (dispatch(frame, handlers, stream)) {
        void reader.cancel().catch(() => undefined);
        return true;
      }
    }
  }
}

function redirectOnUnauthorized(response: Response): boolean {
  if (response.status !== 401) return false;
  window.location.assign(new URL("/login?reason=session", window.location.origin));
  return true;
}

export type AnswerResult = "ok" | "gone" | "failed";

export async function answerApproval(id: string, decision: ApprovalDecision): Promise<AnswerResult> {
  try {
    const response = await fetch(`/backend/chat/approvals/${encodeURIComponent(id)}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ decision }),
    });
    if (redirectOnUnauthorized(response)) return "failed";
    if (response.status === 404) return "gone";
    return response.ok ? "ok" : "failed";
  } catch {
    return "failed";
  }
}

async function streamPost(
  url: string,
  body: MessageBody | RetryBody,
  signal: AbortSignal,
  handlers: StreamHandlers,
  stream: Dictionary["chat"]["stream"],
): Promise<void> {
  let received = false;
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { "content-type": "application/json", accept: "text/event-stream" },
      body: JSON.stringify({
        ...body,
        knowledge: body.knowledge || undefined,
        webSearch: body.webSearch ? true : undefined,
      }),
      signal,
    });
    received = true;
    if (redirectOnUnauthorized(response)) return;
    if (!response.ok || !response.body) {
      const envelope = response.ok ? null : await readEnvelope(response);
      handlers.onError(envelope?.message ?? stream.fallback, envelope?.code);
      return;
    }
    const finished = await readFrames(response.body, handlers, stream);
    if (!finished) handlers.onDropped();
  } catch (error) {
    if (isAbort(error)) handlers.onStopped();
    else if (received) handlers.onDropped();
    else handlers.onError(stream.fallback, undefined, true);
  }
}

function conversationUrl(conversationId: string): string {
  return `/backend/chat/conversations/${encodeURIComponent(conversationId)}`;
}

export async function streamResume(
  conversationId: string, signal: AbortSignal, handlers: StreamHandlers,
  stream: Dictionary["chat"]["stream"],
): Promise<"none" | "attached"> {
  try {
    const response = await fetch(`${conversationUrl(conversationId)}/stream`, {
      signal, headers: { accept: "text/event-stream" }, cache: "no-store",
    });
    if (redirectOnUnauthorized(response)) return "attached";
    if (response.status === 204) return "none";
    if (!response.ok) {
      const envelope = await readEnvelope(response);
      handlers.onError(envelope?.message ?? stream.fallback, envelope?.code);
    } else if (!response.body || !await readFrames(response.body, handlers, stream)) {
      handlers.onDropped();
    }
  } catch (error) {
    if (isAbort(error)) handlers.onStopped();
    else handlers.onDropped();
  }
  return "attached";
}

export async function stopTurn(conversationId: string): Promise<void> {
  try {
    await fetch(`${conversationUrl(conversationId)}/stop`, { method: "POST" });
  } catch {
    return;
  }
}

export function streamMessage(
  conversationId: string,
  body: MessageBody,
  signal: AbortSignal,
  handlers: StreamHandlers,
  stream: Dictionary["chat"]["stream"],
): Promise<void> {
  return streamPost(`${conversationUrl(conversationId)}/messages`, body, signal, handlers, stream);
}

export function streamRetry(
  conversationId: string,
  messageId: string,
  body: RetryBody,
  signal: AbortSignal,
  handlers: StreamHandlers,
  stream: Dictionary["chat"]["stream"],
): Promise<void> {
  const url = `${conversationUrl(conversationId)}/messages/${encodeURIComponent(messageId)}/retry`;
  return streamPost(url, body, signal, handlers, stream);
}
