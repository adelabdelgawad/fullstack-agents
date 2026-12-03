import { createContext, useContext, type ReactNode } from "react";

export type AgentTab = "Information" | "Console" | "Chat" | "Herdr";
export type AgentView = AgentTab | "Status" | "Issues" | "Runs" | "Terminal" | "Team" | "Scores";
export type AgentTabs = {
  render(tab: AgentTab, agentId: string, close: () => void): ReactNode;
  tabsFor?: (agentId: string) => readonly AgentView[];
};
const Context = createContext<AgentTabs>({ render: () => null });
export const AgentTabsProvider = Context.Provider;
export const useAgentTabs = () => useContext(Context);
