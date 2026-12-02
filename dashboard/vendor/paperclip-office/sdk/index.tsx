import { createContext, useCallback, useContext, type MouseEvent, type ReactNode } from "react";

export type Params = Record<string, unknown>;
export interface HostValue {
  get(key: string, params?: Params): unknown;
  refresh(): Promise<unknown>;
  act(key: string, params: Params): Promise<unknown>;
  go(path: string): void;
}
const Host = createContext<HostValue | null>(null);

export function PaperclipHost({ value, children }: { value: HostValue; children: ReactNode }) {
  return <Host.Provider value={value}>{children}</Host.Provider>;
}

function useHost() {
  const host = useContext(Host);
  if (!host) throw new Error("PaperclipHost is missing");
  return host;
}

export function usePluginData<T>(key: string, params?: Params) {
  const host = useHost();
  const refresh = useCallback(() => host.refresh(), [host]);
  let data: T | undefined;
  let error: Error | null = null;
  try {
    data = host.get(key, params) as T | undefined;
  } catch (cause) {
    error = cause instanceof Error ? cause : new Error(String(cause));
  }
  return { data, error, loading: false, refresh };
}

export function usePluginAction(key: string) {
  const host = useHost();
  return useCallback((params: Params) => host.act(key, params), [host, key]);
}

export function useHostNavigation() {
  const host = useHost();
  return {
    navigate: host.go,
    linkProps: (path: string) => ({
      href: "#",
      onClick: (event: MouseEvent) => {
        event.preventDefault();
        host.go(path);
      },
    }),
  };
}

export interface PluginPageProps {
  context: { companyId: string; companyPrefix?: string };
}
export type PluginSidebarProps = PluginPageProps;
export type PluginWidgetProps = PluginPageProps;
// Worker types are compiled with the verbatim copy, but never execute in the host.
export type Agent = any;
export interface PluginContext {
  db: { query<T>(sql: string, params: unknown[]): Promise<T[]> };
}
