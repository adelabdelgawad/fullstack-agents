/// <reference types="vitest" />
import { tanstackRouter } from "@tanstack/router-plugin/vite";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { paperclip } from "./vite/paperclip";
import { assist } from "./vite/assist";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [assist(), paperclip(), tailwindcss(), tanstackRouter({ autoCodeSplitting: false }), react()],
  define: { __LIMEZU__: "false" },
  base: "/next/",
  server: {
    proxy: {
      "/api": { target: "http://127.0.0.1:8799", ws: true },
      "/static": "http://127.0.0.1:8799",
      // Serve the authenticated production build from the local dashboard.
      "/next": "http://127.0.0.1:8799",
    },
  },
  build: {
    outDir: "../plugins/fullstack-agents/scripts/lib/dashboard-react",
    emptyOutDir: true,
    cssCodeSplit: false,
    modulePreload: false,
    rollupOptions: {
      output: {
        inlineDynamicImports: true,
        entryFileNames: "app.js",
        chunkFileNames: "app-[name].js",
        assetFileNames: "app.[ext]",
      },
    },
  },
  test: { environment: "jsdom", include: ["src/**/*.test.ts", "src/**/*.test.tsx"] },
});
