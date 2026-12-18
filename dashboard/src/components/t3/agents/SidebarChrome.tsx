import { ChartNoAxesColumnIcon, SettingsIcon, GitPullRequest, CircleArrowUp } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "../utils";
import { SidebarFooter, SidebarMenu, SidebarMenuButton, SidebarMenuItem } from "./SidebarPrimitives";
import { SharedTooltipTrigger } from "./shared-tooltip";

export function SidebarChromeHeader({ children }: { children: ReactNode }) {
  return (
    <div className={cn("relative flex h-[var(--workspace-topbar-height)] shrink-0 flex-row items-center gap-2 pr-3")}>
      <div className="relative z-10 flex h-8 min-w-0 flex-1 flex-wrap content-start items-center gap-x-2 overflow-hidden py-0.5">
        <div className="flex shrink-0 items-center gap-1">{children}</div>
      </div>
    </div>
  );
}
function SidebarUtilityItem({ icon, label, onClick }: { icon: ReactNode; label: string; onClick: () => void }) {
  return (
    <SidebarMenuItem className="shrink-0">
      <SharedTooltipTrigger
        render={
          <SidebarMenuButton aria-label={label} onClick={onClick} size="icon">
            {icon}
          </SidebarMenuButton>
        }
        label={label}
      />
    </SidebarMenuItem>
  );
}

export function SidebarChromeFooter({
  settings,
  git,
  usage,
  action,
}: {
  settings: () => void;
  git: () => void;
  usage: () => void;
  action: () => void;
}) {
  return (
    <SidebarFooter className="@container">
      <div>
        <SidebarMenu className="flex-row items-center @max-[14.5rem]:has-[[data-host-pressure]]:[&_[data-size=icon]]:max-w-6">
          <SidebarUtilityItem icon={<SettingsIcon />} label="Settings" onClick={settings} />
          <SidebarUtilityItem icon={<GitPullRequest />} label="Git changes" onClick={git} />
          <SidebarUtilityItem icon={<ChartNoAxesColumnIcon />} label="Usage" onClick={usage} />
          <li className="flex-1" />
          <SidebarUtilityItem icon={<CircleArrowUp />} label="Cards" onClick={action} />
        </SidebarMenu>
      </div>
    </SidebarFooter>
  );
}
