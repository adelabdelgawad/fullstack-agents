import { Fragment, type CSSProperties, type ReactNode } from "react";
import {
  CircleDashedIcon,
  CircleDotDashedIcon,
  CircleCheck as CircleCheckFilledIcon,
  UnplugIcon,
  CircleHelp as CircleHelpFilledIcon,
  UserRound as UserAlertFilledIcon,
  User as UserFilledIcon,
  ShieldAlert as ShieldAlertFilledIcon,
  CircleAlert as CircleAlertFilledIcon,
  AlarmClock as AlarmClockFilledIcon,
  Sun,
  GitBranch,
} from "lucide-react";
import { cn } from "../utils";
import { formatRelativeTime } from "./timestampFormat";
import { msg, mSource, useGT, type MessageResolver } from "./messages";
import { textDirection } from "./textDirection";
import {
  resolveSidebarRowLines,
  sidebarRowItemFlexClassName,
  type SidebarRowLine,
  type SidebarRowToken,
  type SidebarRowLayout,
} from "./sidebarRowLayout";
import { ThreadWorktreeIndicator } from "./ThreadStatusIndicators";
import type { ThreadItem } from "./CommandPaletteThreadItems";
import { ago } from "../../../lib/format";

type ThreadListStatus =
  | "preparing"
  | "working"
  | "waiting"
  | "approval"
  | "input"
  | "action"
  | "request"
  | "limited"
  | "failed"
  | "idle";
function compactSidebarTimeLabel(timestamp: string, nowMs: number, resolve: MessageResolver) {
  const parts = formatRelativeTime(timestamp, nowMs, resolve);
  if (parts === null) return "";
  return parts.suffix === null ? resolve(msg({ context: "relative time" })`now`) : parts.value;
}

export function RelativeTimeLabel(props: { timestamp: string | null }) {
  return props.timestamp === null ? null : compactSidebarTimeLabel(props.timestamp, Date.now(), mSource);
}
const LINE_BADGE_ROOM_CLASS_NAME = "-mr-0.75 pr-0.75";
export function sidebarCardHeightRem(input: {
  middleFolds: boolean;
  bottomFolds: boolean;
  titleLine: Exclude<SidebarRowLine, "hidden">;
  reservesWrappedTitle: boolean;
}): number {
  return (
    (16 +
      20 +
      (input.middleFolds ? 0 : 24) +
      (input.bottomFolds ? 0 : input.titleLine === "bottom" ? 22 : 18) +
      (input.reservesWrappedTitle ? 20 : 0)) /
    16
  );
}
const TOP_STATUS_ICONS = {
  connection: UnplugIcon,
  working: CircleDashedIcon,
  waiting: CircleDotDashedIcon,
  input: CircleHelpFilledIcon,
  action: UserAlertFilledIcon,
  request: UserFilledIcon,
  approval: ShieldAlertFilledIcon,
  failed: CircleAlertFilledIcon,
  done: CircleCheckFilledIcon,
  woke: AlarmClockFilledIcon,
} as const;

export function TopStatusIcon(props: { icon: keyof typeof TOP_STATUS_ICONS; className?: string | undefined }) {
  const Icon = TOP_STATUS_ICONS[props.icon];
  // Icons center on the line box; Inter's caps sit half a pixel above its middle.
  return <Icon aria-hidden className={cn("size-3.5 shrink-0 -translate-y-[0.5px]", props.className)} />;
}

/** A thread's status as rows show it: label, icon and color. Null when there is nothing to show. */
export function resolveThreadStatusPresentation(
  gt: ReturnType<typeof useGT>,
  input: {
    readonly status: ThreadListStatus;
    /** The thread works on an active goal. */
    readonly goal: boolean;
    readonly woke: boolean;
    readonly unread: boolean;
  },
) {
  return input.status === "preparing" || input.status === "working"
    ? {
        label:
          input.status === "preparing"
            ? gt`Setting up`
            : input.goal
              ? gt({ context: "thread status: working on a goal" })`Goal`
              : gt({ context: "thread status" })`Working`,
        icon: "working" as const,
        className: "text-info-foreground",
      }
    : input.status === "waiting"
      ? {
          label: gt({ context: "thread status" })`Waiting`,
          icon: "waiting" as const,
          className: "text-muted-foreground",
        }
      : input.status === "approval"
        ? {
            label: gt({ context: "thread status: needs approval" })`Approval`,
            icon: "approval" as const,
            className: "text-warning-foreground",
          }
        : input.status === "input"
          ? {
              label: gt({ context: "thread status: needs user input" })`Input`,
              icon: "input" as const,
              className: "text-indigo-600 dark:text-indigo-300",
            }
          : input.status === "action"
            ? {
                label: gt({
                  context: "thread status: the agent waits until the user does something outside the thread",
                })`Needs you`,
                icon: "action" as const,
                className: "text-indigo-600 dark:text-indigo-300",
              }
            : input.status === "request"
              ? {
                  label: gt({ context: "thread status: guest request" })`Request`,
                  icon: "request" as const,
                  className: "text-guest-foreground",
                }
              : input.status === "limited"
                ? {
                    label: gt({ context: "thread status: usage limited" })`Limited`,
                    icon: "failed" as const,
                    className: "text-warning-foreground",
                  }
                : input.status === "failed"
                  ? {
                      label: gt({ context: "thread status" })`Failed`,
                      icon: "failed" as const,
                      className: "text-error-foreground",
                    }
                  : input.woke
                    ? {
                        label: gt({ context: "thread status: woke from snooze" })`Woke`,
                        icon: "woke" as const,
                        className: "text-info-foreground",
                      }
                    : input.unread
                      ? {
                          label: gt({ context: "thread status" })`Done`,
                          icon: "done" as const,
                          className: "text-success-foreground",
                        }
                      : null;
}

export function ThreadTopStatusLabel({
  topStatus,
  durationStart,
}: {
  topStatus: NonNullable<ReturnType<typeof resolveThreadStatusPresentation>>;
  durationStart: number | null;
}) {
  return (
    <span className={cn("inline-flex items-center gap-1 font-medium", topStatus.className)}>
      <TopStatusIcon icon={topStatus.icon} />
      {topStatus.label}
      {durationStart !== null ? <span aria-hidden>{ago(durationStart)}</span> : null}
    </span>
  );
}

export function SidebarThreadRow(props: {
  thread: ThreadItem;
  section: string;
  layout: SidebarRowLayout;
  projectDisplayName: string;
  isActive: boolean;
}) {
  const gt = useGT();
  const { thread } = props;
  const threadKey = thread.key;
  const variant = "card";
  const shouldRecede = props.section === "settled" && !props.isActive;
  const topStatus = resolveThreadStatusPresentation(gt, {
    status: thread.waiting ? "waiting" : "idle",
    unread: thread.done,
    goal: false,
    woke: false,
  });
  const statusNode = topStatus ? (
    <ThreadTopStatusLabel topStatus={topStatus} durationStart={thread.waiting ? thread.updated : null} />
  ) : null;
  const activityTime = <RelativeTimeLabel timestamp={thread.updatedAt} />;
  const rowSurfaceClassName = cn(
    "group/sidebar-row relative w-full cursor-pointer overflow-hidden rounded-md text-left outline-none select-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring",
    props.isActive
      ? "bg-sidebar-row-active text-sidebar-foreground light:ring-1 light:ring-inset light:ring-sidebar-border/70 forced-colors:outline-2 forced-colors:outline-solid forced-colors:-outline-offset-2"
      : shouldRecede
        ? "text-sidebar-muted-foreground/75 hover:bg-sidebar-row-hover hover:text-sidebar-foreground"
        : "bg-transparent text-sidebar-foreground hover:bg-sidebar-row-hover",
  );
  const titleStretches =
    variant !== "card" ||
    !(["top", "middle", "bottom"] as const).some(
      (line) =>
        props.layout[line].some((token) => token.id === "title") &&
        props.layout[line].some((token) => token.id === "spacer"),
    );
  // Cards can let a long title wrap onto a second line; slim and folder rows stay one line.
  const titleWraps =
    variant === "card" &&
    (["top", "middle", "bottom"] as const).some((line) =>
      props.layout[line].some((token) => token.id === "title" && token.form === "wrap"),
    );
  const title = (
    <span
      className={cn(
        "min-w-0 text-start text-sm transition-opacity motion-reduce:transition-none",
        sidebarRowItemFlexClassName({ id: "title", form: null, key: "title" }, titleStretches),
        shouldRecede ? "font-normal" : "font-medium",
        titleWraps ? "line-clamp-2 break-words whitespace-normal" : "truncate",
        shouldRecede
          ? "text-sidebar-foreground/75 group-hover/sidebar-row:text-sidebar-foreground"
          : "text-sidebar-foreground",
      )}
      dir={textDirection(thread.title)}
    >
      {thread.title}
    </span>
  );
  const projectFavicon = (
    <span className="project-chip" data-empty={!thread.project}>
      {thread.project.slice(0, 2).toUpperCase()}
    </span>
  );
  const checkoutThread = thread;
  const worktreeIndicator = thread.worktreePath ? (
    <ThreadWorktreeIndicator thread={thread} />
  ) : (
    <GitBranch className="size-3 shrink-0" />
  );
  const branchName = <span className="truncate">{thread.branch}</span>;
  const compactBranch = worktreeIndicator;
  const providerIcon =
    thread.running || thread.waiting ? <Sun data-running-agent className="size-3.5 text-orange-400" /> : null;
  const itemNode = (token: SidebarRowToken): ReactNode => {
    switch (token.id) {
      case "projectIcon":
        return projectFavicon;
      case "projectName":
        return props.projectDisplayName ? (
          <span
            className={cn(
              "truncate font-normal text-secondary-label text-xs",
              sidebarRowItemFlexClassName(token, titleStretches),
            )}
            dir={textDirection(props.projectDisplayName)}
          >
            {props.projectDisplayName}
          </span>
        ) : null;
      case "branch":
        if (!checkoutThread.branch) return null;
        return token.form === "compact" ? (
          compactBranch
        ) : (
          <span
            className={cn(
              "flex items-center gap-1.5 text-secondary-label text-xs",
              sidebarRowItemFlexClassName(token, titleStretches),
            )}
          >
            {worktreeIndicator}
            <span className="flex min-w-0">{branchName}</span>
          </span>
        );
      case "agents":
        if (!providerIcon) return null;
        return (
          <span aria-hidden className="pointer-events-none inline-flex shrink-0 items-center gap-1">
            {providerIcon}
          </span>
        );
      case "spacer":
        return (
          <span
            className={cn(
              sidebarRowItemFlexClassName(token, titleStretches),
              // An empty spacer still adds a gap, which would cut a truncated title short.
              variant === "card" && "-ml-1.5",
            )}
          />
        );
      case "time":
        return (
          // Inline, the status shrinks last rather than spilling, and its icon matches the line's text.
          <span className="min-w-0 shrink-[0.01] truncate text-secondary-label text-xs tabular-nums [&_svg]:size-3.5">
            {statusNode ?? activityTime}
          </span>
        );
      case "title":
        return title;
      default:
        return null;
    }
  };
  // Each item is built once per render, though line folding asks for it before the line draws it.
  const builtNodes = new Map<string, ReactNode>();
  const nodeFor = (token: SidebarRowToken) => {
    if (!builtNodes.has(token.key)) builtNodes.set(token.key, itemNode(token));
    return builtNodes.get(token.key) ?? null;
  };
  const renderLine = (_line: Exclude<SidebarRowLine, "hidden">, tokens: ReadonlyArray<SidebarRowToken>) => {
    return tokens
      .map((token) => ({ token, node: nodeFor(token) }))
      .filter((item) => item.node !== null)
      .map((item) => <Fragment key={item.token.key}>{item.node}</Fragment>);
  };
  const titleLine =
    (["top", "middle", "bottom"] as const).find((line) => props.layout[line].some((token) => token.id === "title")) ??
    "middle";
  // Under Fit, a wrapped title takes a second line only when it needs one. Same height reserves it,
  // and so does the top line, where hover controls narrow the title and would make it rewrap.
  const titleGrows = titleWraps && titleLine !== "top" && props.layout.keepLines.length === 0;
  const inFolderVariant = false;
  const resolvedLines = resolveSidebarRowLines({
    lines: props.layout,
    titleLine,
    keepLines: props.layout.keepLines,
    hasContent: (token) => nodeFor(token) !== null,
  });
  const middleFolds = resolvedLines.middle === null;
  const bottomFolds = resolvedLines.bottom === null;
  const tokensFor = (line: "top" | "middle" | "bottom") => resolvedLines[line] ?? [];
  // A time that ends the top line sits in the status slot, where hover swaps it for row controls.
  // Read from the layout: agents folded in from another line join after it.
  const slotTime = props.layout.top.at(-1)?.id === "time" ? props.layout.top.at(-1) : undefined;
  const timeInStatusSlot = slotTime !== undefined;
  // A hidden time leaves the status in the corner, so a status never goes missing.
  const statusInSlot = timeInStatusSlot || props.layout.hidden.some((token) => token.id === "time");
  const topTokens = tokensFor("top").filter((token) => token !== slotTime);
  // The pin sits after a leading project icon, where it sat before the line could be arranged.
  const leadingTopTokens = topTokens[0]?.id === "projectIcon" ? 1 : 0;
  const metaLine = bottomFolds ? null : (
    <div
      className={cn(
        // A kept line holds its height with nothing on it.
        "mt-0.5 flex min-h-4 min-w-0 items-center gap-1.5 overflow-x-clip text-secondary-label text-xs",
        // Clipped across only: the line can be shorter than the badge's reach below the icon.
        LINE_BADGE_ROOM_CLASS_NAME,
        titleLine === "bottom" &&
          !inFolderVariant &&
          (titleWraps ? (titleGrows ? "min-h-5 items-start" : "h-10 items-start") : "h-5"),
      )}
    >
      {renderLine("bottom", tokensFor("bottom"))}
    </div>
  );
  const titleLineItems = renderLine("middle", tokensFor("middle"));
  // Matches the rendered height so content-visibility reserves the right space before a row paints.
  // A growing title is hinted at one line: a card that has not painted yet can be one line short.
  // Summed in px at the 16px default, then set in rem so the card grows with the interface font
  // size like its contents do.
  const cardHeight = `${sidebarCardHeightRem({
    middleFolds,
    bottomFolds,
    titleLine,
    reservesWrappedTitle: titleWraps && !titleGrows,
  })}rem`;
  return (
    <li
      data-thread-item={threadKey}
      data-sidebar-section={props.section}
      // The hints are the rendered heights inside py-0.5. Revealing the open thread measures rows
      // that have not rendered yet, so a hint off by a pixel lands it a pixel short per row above.
      className={cn("list-none py-0.5 [content-visibility:auto]")}
      style={{ containIntrinsicSize: `auto ${cardHeight}` }}
    >
      <button
        type="button"
        data-sidebar-row={threadKey}
        aria-current={props.isActive}
        aria-label={thread.title}
        title={thread.title}
        data-testid="sidebar-row-card"
        className={rowSurfaceClassName}
        onClick={thread.run}
      >
        {/* Set through a class, not an inline height: without app CSS (browser tests), the
            unstyled contents would overflow a fixed height onto the next card. */}
        <div
          className={cn(
            "relative z-10 px-(--sidebar-row-content-inset) py-(--sidebar-content-inset)",
            titleGrows ? "min-h-(--sidebar-card-height)" : "h-(--sidebar-card-height)",
          )}
          style={{ "--sidebar-card-height": cardHeight } as CSSProperties}
        >
          <div
            className={cn(
              "flex min-w-0 gap-1.5",
              titleWraps && titleLine === "top" ? "h-10 items-start" : "h-5 items-center",
            )}
          >
            {/* Clipped, so a crowded line cannot push the status slot and its hover controls out of
                the card. */}
            <div className={cn("flex min-w-0 flex-1 items-center gap-1.5 overflow-x-clip", LINE_BADGE_ROOM_CLASS_NAME)}>
              {renderLine("top", topTokens.slice(0, leadingTopTokens))}
              {renderLine("top", topTokens.slice(leadingTopTokens))}
            </div>
            <span
              className={cn(
                "group/sidebar-status-slot relative ml-auto flex h-5 shrink-0 items-stretch justify-end text-xs",
              )}
            >
              <span className={cn("flex items-center self-center justify-self-end tabular-nums text-secondary-label")}>
                {statusInSlot && statusNode !== null ? statusNode : timeInStatusSlot ? activityTime : null}
              </span>
            </span>
          </div>
          {middleFolds ? null : (
            <div
              className={cn(
                "mt-1 flex min-w-0 gap-1.5 overflow-x-clip",
                LINE_BADGE_ROOM_CLASS_NAME,
                titleWraps && titleLine === "middle"
                  ? titleGrows
                    ? "min-h-5 items-start"
                    : "h-10 items-start"
                  : "h-5 items-center",
              )}
            >
              {titleLineItems}
            </div>
          )}
          {metaLine}
        </div>
      </button>
    </li>
  );
}
