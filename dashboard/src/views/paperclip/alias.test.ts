// @vitest-environment node
import { expect, it } from "vitest";
import { paperclip } from "../../../vite/paperclip";

it("resolves the vendor monitor import to the dashboard fork", () => {
  const resolve = paperclip().resolveId as (source: string, importer: string) => string;
  const importer = new URL("../../../vendor/paperclip-office/src/ui/index.tsx", import.meta.url).pathname;
  for (const source of ["./AgentMonitor", "./AgentMonitor.js"]) {
    expect(resolve(source, importer)).toMatch(/src\/views\/paperclip\/AgentMonitor.tsx$/);
  }
});
