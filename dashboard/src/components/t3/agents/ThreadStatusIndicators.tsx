import { FolderGit2Icon } from "lucide-react";
import { SharedTooltipTrigger } from "./shared-tooltip";
import { useGT } from "./messages";
type SidebarThreadSummary = { id:string; branch?:string; worktreePath?:string };
export function ThreadWorktreeIndicator({
  thread,
}: {
  thread: Pick<SidebarThreadSummary, "id" | "branch" | "worktreePath">;
}) {
  const gt = useGT();
  const worktreePath = thread.worktreePath?.trim();
  if (!worktreePath) {
    return null;
  }

  const displayPath = worktreePath;
  const tooltip = thread.branch
    ? gt`Worktree: ${{ path: displayPath }} (${{ branch: thread.branch }})`
    : gt`Worktree: ${{ path: displayPath }}`;

  return (
    <SharedTooltipTrigger
      render={
        <span
          role="img"
          aria-label={tooltip}
          data-testid={`thread-worktree-${thread.id}`}
          className="inline-flex items-center justify-center"
        />
      }
      side="top"
      label={tooltip}
    >
      <FolderGit2Icon className="size-3.5 shrink-0 text-icon-muted" />
    </SharedTooltipTrigger>
  );
}
