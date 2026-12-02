import { createContext, useContext, type ReactNode } from "react";

export type AgentTab = "Information" | "Console";
export type AgentTabs = { render(tab: AgentTab, agentId: string, close: () => void): ReactNode };
const Context = createContext<AgentTabs>({ render: () => null });
export const AgentTabsProvider = Context.Provider;
export const useAgentTabs = () => useContext(Context);
