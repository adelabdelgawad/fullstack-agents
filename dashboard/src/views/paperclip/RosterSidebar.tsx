// Dashboard layer over Paperclip's roster (aliased in vite/paperclip.ts): the left list names sessions and the CTO
// only. A session's workers and helpers (sub-sessions) stay on the floor but are not listed.
import { useMemo, type ComponentProps } from "react";
import { RosterSidebar as PaperclipRoster } from "../../../vendor/paperclip-office/src/ui/RosterSidebar";

export { ROSTER_WIDTH } from "../../../vendor/paperclip-office/src/ui/RosterSidebar";

type Props = ComponentProps<typeof PaperclipRoster>;

export function RosterSidebar({ data, ...rest }: Props) {
  const sessions = useMemo(
    () => (data ? { ...data, agents: data.agents.filter((agent) => agent.role === "lead") } : data),
    [data],
  );
  return <PaperclipRoster data={sessions} {...rest} />;
}
