import { isErrorEnvelope } from "@/lib/api/errors";

export function saveBlob(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

export async function downloadFile(url: string): Promise<string | null> {
  const fallback = "The download failed. Try again.";
  try {
    const response = await fetch(url);
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      return isErrorEnvelope(body) ? body.error.message : fallback;
    }
    const name = response.headers.get("Content-Disposition")?.match(/filename="([^"]+)"/i)?.[1] ?? "export.zip";
    saveBlob(await response.blob(), name);
    return null;
  } catch {
    return fallback;
  }
}
