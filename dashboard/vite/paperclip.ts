// @ts-expect-error The dashboard does not ship @types/node; Vite runs this module in Node.
import { existsSync, readFileSync } from "node:fs";
// @ts-expect-error Node provides this build-time module.
import { dirname, resolve } from "node:path";
// @ts-expect-error Node provides this build-time module.
import { fileURLToPath } from "node:url";
import type { Plugin } from "vite";

const root = fileURLToPath(new URL("../vendor/paperclip-office/", import.meta.url));
const renderer = resolve(root, "vendor/munder-difflin/src/renderer/src");
const stub = "\0paperclip-empty-asset";
const asset = "\0paperclip-url:";
const adapters: Record<string, string> = {
  "@/store/store": "store.ts",
  "@/design/tokens": "tokens.ts",
  "react-i18next": "i18n.ts",
};

export function paperclip(): Plugin {
  return {
    name: "paperclip-office",
    enforce: "pre",
    resolveId(source, importer) {
      if (importer === resolve(root, "src/ui/index.tsx") && /^\.\/AgentMonitor(\.js)?$/.test(source))
        return resolve(root, "../../src/views/paperclip/AgentMonitor.tsx");
      if (importer === resolve(root, "src/ui/index.tsx") && /^\.\/RosterSidebar(\.js)?$/.test(source))
        return resolve(root, "../../src/views/paperclip/RosterSidebar.tsx");
      if (importer === resolve(root, "src/ui/OfficeScene.tsx") && /^\.\/scene-bridge(\.js)?$/.test(source))
        return resolve(root, "../../src/views/paperclip/sceneBridge.ts");
      if (source.startsWith("@/assets/")) return stub;
      if (adapters[source]) return resolve(root, "src/adapters", adapters[source]);
      if (source === "@paperclipai/plugin-sdk" || source === "@paperclipai/plugin-sdk/ui")
        return resolve(root, "sdk/index.tsx");
      if (importer?.startsWith(renderer) && /^\.\/Character(\.js)?$/.test(source))
        return resolve(root, "../../src/views/paperclip/Character.ts");
      if (importer?.startsWith(renderer) && /^\.\/(themeLoader|Camera|cafeteriaLines)(\.js)?$/.test(source))
        return resolve(root, "src/overrides", source.slice(2).replace(/\.js$/, "") + ".ts");
      if (source.startsWith("@/")) {
        for (const ext of [".ts", ".tsx", "/index.ts"]) {
          const path = resolve(renderer, source.slice(2) + ext);
          if (existsSync(path)) return path;
        }
      }
      if (importer?.startsWith(root) && source.endsWith("?url"))
        return asset + resolve(dirname(importer), source.slice(0, -4));
    },
    load(id) {
      if (id === stub) return 'export default "";';
      if (id.startsWith(asset)) {
        const path = id.slice(asset.length);
        const mime = path.endsWith(".png") ? "image/png" : "application/octet-stream";
        return `export default ${JSON.stringify(`data:${mime};base64,${readFileSync(path).toString("base64")}`)};`;
      }
    },
  };
}
