import type { ErrorEnvelope } from "@/lib/types/api";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function isErrorEnvelope(value: unknown): value is ErrorEnvelope {
  if (typeof value !== "object" || value === null || !("error" in value)) {
    return false;
  }
  const { error } = value;
  return (
    typeof error === "object" &&
    error !== null &&
    "code" in error &&
    "message" in error &&
    typeof error.code === "string" &&
    typeof error.message === "string"
  );
}

export function upstreamUnavailable(): ApiError {
  return new ApiError(
    502,
    "upstream_unavailable",
    "The service is not reachable. Try again in a moment.",
  );
}

export function errorResponse(
  status: number,
  code: string,
  message: string,
): Response {
  const body: ErrorEnvelope = { error: { code, message } };
  return Response.json(body, { status });
}
