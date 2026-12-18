import { msg, mSource, type MessageResolver } from "./messages";
export function parseTimestampDate(isoDate: string): Date | null {
  const date = new Date(isoDate);
  return Number.isNaN(date.getTime()) ? null : date;
}
/** `label` is the whole phrase ("5m ago"); `value` and `suffix` split it for styled layouts. */
type RelativeTimeParts = { value: string; suffix: string | null; label: string };
export type RelativeTimeState =
  | { status: "missing" }
  | { status: "invalid" }
  | ({ status: "relative" } & RelativeTimeParts);

const MINUTE_MS = 60_000;
const HOUR_MS = 3_600_000;
const DAY_MS = 86_400_000;

function relativeTimeUnitMs(elapsedMs: number): number {
  if (elapsedMs < HOUR_MS) return MINUTE_MS;
  if (elapsedMs < DAY_MS) return HOUR_MS;
  return DAY_MS;
}

/** Elapsed time floored to formatRelativeTime precision; equal labels yield equal values. */
export function relativeTimeElapsedMs(isoDate: string, nowMs: number = Date.now()): number | null {
  const date = parseTimestampDate(isoDate);
  if (!date) return null;
  const elapsedMs = Math.max(0, nowMs - date.getTime());
  const unitMs = relativeTimeUnitMs(elapsedMs);
  return Math.floor(elapsedMs / unitMs) * unitMs;
}

export function msUntilRelativeTimeChange(
  isoDate: string,
  nowMs: number = Date.now(),
): number | null {
  const date = parseTimestampDate(isoDate);
  if (!date) return null;
  const elapsedMs = Math.max(0, nowMs - date.getTime());
  const unitMs = relativeTimeUnitMs(elapsedMs);
  const nextChangeMs = date.getTime() + (Math.floor(elapsedMs / unitMs) + 1) * unitMs;
  // Delays above 2^31-1 fire immediately; cap safely and let callers reschedule.
  return Math.min(nextChangeMs - nowMs, DAY_MS);
}

export const secondsLabel = (count: number, resolve: MessageResolver) =>
  resolve(msg({ context: "seconds, abbreviated" })`${{ count }}s`);
const minutesLabel = (count: number, resolve: MessageResolver) =>
  resolve(msg({ context: "minutes, abbreviated" })`${{ count }}m`);
const hoursLabel = (count: number, resolve: MessageResolver) =>
  resolve(msg({ context: "hours, abbreviated" })`${{ count }}h`);
const daysLabel = (count: number, resolve: MessageResolver) =>
  resolve(msg({ context: "days, abbreviated" })`${{ count }}d`);

function relativeElapsedLabel(elapsedMs: number, resolve: MessageResolver): string {
  const seconds = Math.floor(elapsedMs / 1000);
  if (seconds < 60) return resolve(msg("just now"));
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return resolve(msg`${{ count: minutes }}m ago`);
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return resolve(msg`${{ count: hours }}h ago`);
  return resolve(msg`${{ count: Math.floor(hours / 24) }}d ago`);
}

export function formatRelativeElapsed(
  elapsedMs: number,
  resolve: MessageResolver = mSource,
): RelativeTimeParts {
  const label = relativeElapsedLabel(elapsedMs, resolve);
  const seconds = Math.floor(elapsedMs / 1000);
  if (seconds < 60) return { value: label, suffix: null, label };
  const ago = resolve(msg({ context: "follows an elapsed time such as 5m" })`ago`);
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return { value: minutesLabel(minutes, resolve), suffix: ago, label };
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return { value: hoursLabel(hours, resolve), suffix: ago, label };
  const days = Math.floor(hours / 24);
  return { value: daysLabel(days, resolve), suffix: ago, label };
}

export function formatRelativeTime(
  isoDate: string,
  nowMs: number = Date.now(),
  resolve: MessageResolver = mSource,
): RelativeTimeParts | null {
  const elapsedMs = relativeTimeElapsedMs(isoDate, nowMs);
  return elapsedMs === null ? null : formatRelativeElapsed(elapsedMs, resolve);
}

export function formatRelativeTimeLabel(
  isoDate: string,
  nowMs: number = Date.now(),
  resolve: MessageResolver = mSource,
) {
  const elapsedMs = relativeTimeElapsedMs(isoDate, nowMs);
  return elapsedMs === null ? "" : relativeElapsedLabel(elapsedMs, resolve);
}
