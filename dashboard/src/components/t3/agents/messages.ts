// FSA uses the English source strings. Resolve the named substitutions in T3's message tags.
export type MessageResolver = (value: string) => string;
export const mSource: MessageResolver = (value) => value;
function source(parts: TemplateStringsArray, ...values: Record<string, string | number>[]) {
  return parts.reduce((text, part, i) => text + (i ? Object.values(values[i - 1])[0] : "") + part, "");
}
export function msg(value: string): string;
export function msg(value: { context: string }): typeof source;
export function msg(...args: Parameters<typeof source>): string;
export function msg(
  value: string | { context: string } | TemplateStringsArray,
  ...args: Record<string, string | number>[]
) {
  if (typeof value === "string") return value;
  return "context" in value ? source : source(value, ...args);
}
export const useGT = () => msg;
