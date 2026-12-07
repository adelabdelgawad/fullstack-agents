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

it("resolves the floor's Character import to the dashboard layer", () => {
  const resolve = paperclip().resolveId as (source: string, importer: string) => string;
  const importer = new URL(
    "../../../vendor/paperclip-office/vendor/munder-difflin/src/renderer/src/scene/office/OfficeFloor.tsx",
    import.meta.url,
  ).pathname;
  for (const source of ["./Character", "./Character.js"]) {
    expect(resolve(source, importer)).toMatch(/src\/views\/paperclip\/Character.ts$/);
  }
});

it("resolves OfficeScene's scene bridge to the dashboard layer that pads departments", () => {
  const resolve = paperclip().resolveId as (source: string, importer: string) => string;
  const importer = new URL("../../../vendor/paperclip-office/src/ui/OfficeScene.tsx", import.meta.url).pathname;
  for (const source of ["./scene-bridge", "./scene-bridge.js"]) {
    expect(resolve(source, importer)).toMatch(/src\/views\/paperclip\/sceneBridge.ts$/);
  }
});
