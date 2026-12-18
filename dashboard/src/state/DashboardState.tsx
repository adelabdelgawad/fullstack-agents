import { RegistryContext } from "@effect/atom-react";
import type { ReactNode } from "react";
import { registry } from "./atoms";

export function DashboardState({ children }: { children: ReactNode }) {
  return <RegistryContext.Provider value={registry}>{children}</RegistryContext.Provider>;
}
