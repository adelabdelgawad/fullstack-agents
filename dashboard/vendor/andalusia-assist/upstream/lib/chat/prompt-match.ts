import type { PromptDto } from "../types/api";

export function matchPrompts(prompts: readonly PromptDto[], search: string): PromptDto[] {
  const query = search.toLowerCase();
  return prompts.filter((prompt) => prompt.title.toLowerCase().includes(query))
    .sort((a, b) => Number(b.mine) - Number(a.mine) || a.title.localeCompare(b.title) || a.id.localeCompare(b.id));
}
