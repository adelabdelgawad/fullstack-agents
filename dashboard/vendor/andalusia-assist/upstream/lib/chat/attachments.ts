import type { AttachmentDto } from "../types/api";
import { envelopeMessage } from "./stream";

export const MAX_FILE_BYTES = 10 * 1024 * 1024;
export const MAX_FILES = 5;

const TOO_BIG = "Files must be 10 MB or smaller.";
const UPLOAD_FAILED = "The file could not be uploaded.";

export type UploadResult = { ok: true; attachment: AttachmentDto } | { ok: false; message: string };

export function checkFile(file: { name: string; size: number }): string | null {
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_FILE_BYTES) return TOO_BIG;
  return null;
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function contentUrl(id: string): string {
  return `/backend/chat/attachments/${id}/content`;
}

async function failureOf(response: Response, file: File, limit: { bytes: number; message: string }): Promise<string> {
  const tooBig = response.status === 413 || (response.status === 502 && file.size > limit.bytes);
  if (tooBig) return limit.message;
  return (await envelopeMessage(response)) ?? UPLOAD_FAILED;
}

export async function uploadAttachment(
  file: File,
  signal: AbortSignal,
  url = "/backend/chat/attachments",
): Promise<UploadResult> {
  const result = await uploadFile<AttachmentDto>(file, signal, url, { bytes: MAX_FILE_BYTES, message: TOO_BIG });
  return result.ok ? { ok: true, attachment: result.item } : result;
}

export async function uploadFile<T>(
  file: File,
  signal: AbortSignal,
  url: string,
  limit: { bytes: number; message: string },
): Promise<{ ok: true; item: T } | { ok: false; message: string }> {
  try {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(url, {
      method: "POST",
      body: form,
      signal,
    });
    if (response.status === 401) {
      window.location.assign(new URL("/login?reason=session", window.location.origin));
      return { ok: false, message: UPLOAD_FAILED };
    }
    if (!response.ok) return { ok: false, message: await failureOf(response, file, limit) };
    return { ok: true, item: (await response.json()) as T };
  } catch {
    return { ok: false, message: UPLOAD_FAILED };
  }
}
