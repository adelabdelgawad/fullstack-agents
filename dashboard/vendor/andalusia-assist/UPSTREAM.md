# andalusia-assist chat UI (vendored copy)

Source: `/home/adel/workspace/andalusia-assist/frontend` at commit `d1a416c` (Andalusia Group internal repository, same owner; no separate licence file).
Copied on 2026-12-02 with `cp -p`, verbatim, for the Office agent window Chat tab (task office-munder O10).

- `upstream/` — the transitive closure of `components/chat/chat-view.tsx` and `components/sidebar/sidebar.tsx`
  (85 files, including `app/globals.css`). These files stay byte-identical to the source; do not edit them.
  Check with: `for f in $(cd upstream && find . -type f); do cmp -s "upstream/$f" "$SRC/$f" || echo "$f"; done`.
- `reference/` — the original files that the copy imports but that cannot run here (Next.js server actions, the
  chat provider that talks to the andalusia-assist API, usage and user menu). Read-only signatures for the glue;
  not compiled and not bundled.
- `glue/` — our replacements, resolved at the same import specifiers (`@/components/chat/chat-provider`,
  `@/app/(app)/*/actions`, `@/components/usage/daily-usage`, `@/components/user-menu`,
  `@/lib/directory/use-directory-search`, `next/link`, `next/navigation`) and the scoped Tailwind stylesheet.
  They feed the copied components from the dashboard's session and conversation data.

Import resolution: `dashboard/vite/assist.ts` (importers under this directory) and `tsconfig.json` here.
