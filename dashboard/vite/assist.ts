// @ts-expect-error Vite runs this build-time module in Node.
import { existsSync } from "node:fs";
// @ts-expect-error Node provides this build-time module.
import { resolve } from "node:path";
// @ts-expect-error Node provides this build-time module.
import { fileURLToPath } from "node:url";
import type { Plugin } from "vite";

const root = fileURLToPath(new URL("../vendor/andalusia-assist/", import.meta.url));
const replacements: Record<string, string> = {
  "@/components/chat/chat-provider": "chat-provider.tsx",
  "@/components/chat/message-actions": "message-actions.tsx",
  "@/app/(app)/chat/actions": "actions-chat.ts",
  "@/app/(app)/settings/actions": "actions-settings.ts",
  "@/app/(app)/artifacts/actions": "actions-artifacts.ts",
  "@/components/usage/daily-usage": "daily-usage.tsx",
  "@/components/user-menu": "user-menu.tsx",
  "@/lib/directory/use-directory-search": "use-directory-search.ts",
  "next/link": "next-link.tsx",
  "next/navigation": "next-navigation.ts",
};

export function assist(): Plugin {
  return {
    name: "andalusia-assist",
    enforce: "pre",
    resolveId(source, importer) {
      if (!importer?.startsWith(root)) return;
      if (replacements[source]) return resolve(root, "glue", replacements[source]);
      if (!source.startsWith("@/")) return;
      for (const ext of [".ts", ".tsx", "/index.ts"]) {
        const path = resolve(root, "upstream", source.slice(2) + ext);
        if (existsSync(path)) return path;
      }
      // Never let Paperclip's unrelated @/ alias resolve an Assist import.
      throw new Error(`Unresolved Assist import: ${source}`);
    },
  };
}
