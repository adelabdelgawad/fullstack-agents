import type { Dictionary } from "../i18n/dictionary";
import type { ModelDto } from "../types/api";

export const EFFORTS = ["low", "medium", "high", "xhigh", "max"];

export const DEFAULT_EFFORT = "medium";
const EFFORT_KEY = "aa_effort";

export function effortLabel(id: string, models: Dictionary["chat"]["models"]): string {
  return Object.hasOwn(models, id) ? models[id as keyof typeof models] : id;
}

export function pickModel(
  models: ModelDto[],
  conversationModel: string | null,
  userDefault: string | null,
): string {
  const has = (id: string | null) => (id !== null && models.some((m) => m.id === id) ? id : undefined);
  return (
    has(conversationModel) ??
    has(userDefault) ??
    models.find((m) => m.isDefault)?.id ??
    models.find((m) => m.tier === "primary")?.id ??
    models[0]?.id ??
    ""
  );
}

export function effortFor(model: ModelDto | undefined, chosen: string): string | undefined {
  return model?.efforts.includes(chosen) ? chosen : undefined;
}

export function readEffort(): string | null {
  try {
    const value = localStorage.getItem(EFFORT_KEY);
    return value && EFFORTS.includes(value) ? value : null;
  } catch {
    return null;
  }
}

export function writeEffort(value: string): void {
  try {
    localStorage.setItem(EFFORT_KEY, value);
  } catch {
    // storage unavailable: the choice lasts for this page only
  }
}
