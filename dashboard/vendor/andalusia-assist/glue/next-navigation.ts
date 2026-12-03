import { useAssistSelection } from "./chat-provider";

export function useRouter() {
  const { select } = useAssistSelection();
  return { push(path: string) { if (path.startsWith("/chat/")) select(decodeURIComponent(path.slice(6))); }, refresh() {} };
}
export function usePathname() { return `/chat/${useAssistSelection().selected}`; }
