let counter = 0;

/** A key unique within this page, for React lists. Not `crypto.randomUUID`: that only exists in secure
 * contexts, and the app is also served over plain HTTP on the LAN. */
export function localKey(): string {
  counter += 1;
  return `k${Date.now().toString(36)}${counter.toString(36)}`;
}
