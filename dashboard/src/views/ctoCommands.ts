import catalog from "../../../plugins/fullstack-agents/scripts/lib/cto_commands.json";

export const commands = catalog;

export function parseDraft(draft: string) {
  const text = draft.trim();
  const match = /^\/(\w+)(?:\s+([\s\S]*))?$/.exec(text);
  const command = match && commands.find((item) => item.name === match[1]);
  if (!command) return { text, local: "", missing: false };
  const body = match?.[2] || "";
  if (!command.prompt) return { text: "", local: command.name, missing: Boolean(body) };
  return {
    text: [command.prompt, body].filter(Boolean).join("\n"),
    local: "",
    missing: !body && command.name !== "status",
  };
}
