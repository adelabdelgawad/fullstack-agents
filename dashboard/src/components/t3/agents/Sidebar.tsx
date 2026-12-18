import { useRef, useState, type ReactNode } from "react";
import { ListFilter, FolderPlus, PanelLeft } from "lucide-react";
import { cn } from "../utils";
import { SidebarContent, SidebarGroup } from "./SidebarPrimitives";
import { SidebarChromeHeader, SidebarChromeFooter } from "./SidebarChrome";
import { SidebarThreadHeader, SidebarHeaderIconButton } from "./SidebarThreadHeader";
import { SidebarSectionHeader } from "./SidebarListMarkers";
import { SidebarThreadRow } from "./SidebarThreadRow";
import { resolveSidebarRowLayout } from "./sidebarRowLayout";
import { deriveThreadListShelves, partitionSidebarThreads } from "./threadList";
import { useCommandPaletteThreadItems, type ThreadItem } from "./CommandPaletteThreadItems";
import { useGT } from "./messages";
import type { Card } from "../../../lib/types";
import { isAdmin } from "../../../account";
import { openNewSession } from "../../../terminal/HerdrOverlay";

const layout = resolveSidebarRowLayout({
  top: ["projectIcon", "projectName", "spacer", "time"],
  middle: ["title"],
  bottom: ["branch:wide", "spacer", "agents"],
});

export function Sidebar(props: {
  cards: Card[];
  selected?: string;
  select: (card: Card) => void;
  search: string;
  changeSearch: (value: string) => void;
  toggle: () => void;
  favouriteOnly: boolean;
  toggleFavourite: () => void;
  git: () => void;
  usage: () => void;
  showCards: () => void;
}) {
  const gt = useGT();
  const threadSearchInputRef = useRef<HTMLInputElement>(null);
  const [workingShelfExpanded, setWorkingShelfExpanded] = useState(true);
  const [settledShelfExpanded, setSettledShelfExpanded] = useState(false);
  const toggleWorkingShelf = () => setWorkingShelfExpanded((value) => !value);
  const toggleSettledShelf = () => setSettledShelfExpanded((value) => !value);
  const { threadItems } = useCommandPaletteThreadItems({ threads: props.cards, runThread: props.select });
  const { activeThreads, workingThreads, settledThreads } = partitionSidebarThreads(threadItems);
  const { visibleWorkingThreads, renderedSettledThreads, settledCount } = deriveThreadListShelves({
    workingThreads,
    settledThreads,
    snoozedThreads: [],
    snoozedShelfExpanded: false,
    workingShelfExpanded,
    settledShelfExpanded,
    workingRouteThreadKey: props.selected ?? null,
    parkedRouteThreadKey: props.selected ?? null,
    settledLimit: settledThreads.length,
  });
  const rows = (threads: readonly ThreadItem[], section: string) =>
    threads.map((thread) => (
      <SidebarThreadRow
        key={thread.key}
        thread={thread}
        section={section}
        layout={layout}
        projectDisplayName={thread.project || "No project"}
        isActive={thread.key === props.selected}
      />
    ));
  const items: ReactNode[] = [];
  if (activeThreads.length)
    items.push(
      <li key="active" className="active-sessions">
        <ul role="presentation" className="relative flex flex-col gap-px">
          {rows(activeThreads, "active")}
        </ul>
      </li>,
    );
  if (!threadItems.length) items.push(<li key="empty">No matching sessions</li>);
  for (const marker of ["working-header", "settled-header"]) {
    switch (marker) {
      case "working-header":
        items.push(
          <SidebarSectionHeader
            key="working-shelf-header"
            marker="working-header"
            className="mt-auto"
            label={gt({ context: "sidebar section" })`Working`}
            count={workingThreads.length}
            toggle={{
              expanded: workingShelfExpanded,
              onToggle: toggleWorkingShelf,
            }}
          />,
        );
        items.push(...rows(visibleWorkingThreads, "working"));
        break;
      case "settled-header":
        items.push(
          <SidebarSectionHeader
            key="settled-shelf-header"
            marker="settled-header"
            className={cn(workingThreads.length === 0 && "mt-auto")}
            label={gt({ context: "sidebar section" })`Settled`}
            count={settledCount}
            toggle={{
              expanded: settledShelfExpanded,
              onToggle: toggleSettledShelf,
            }}
          />,
        );
        items.push(...rows(renderedSettledThreads, "settled"));
        break;
    }
  }
  return (
    <nav aria-label="Sessions">
      <SidebarChromeHeader>
        <SidebarHeaderIconButton label="Hide sessions" onClick={props.toggle}>
          <PanelLeft />
        </SidebarHeaderIconButton>
        <strong>Agents</strong>
      </SidebarChromeHeader>
      <SidebarContent
        className="min-h-full"
        fixedHeader={
          <SidebarGroup className="z-[1]">
            <SidebarThreadHeader
              hasProjects
              projectScope={
                <>
                  <SidebarHeaderIconButton
                    label="Favourites only"
                    title="Favourites only"
                    aria-pressed={props.favouriteOnly}
                    onClick={props.toggleFavourite}
                  >
                    <ListFilter />
                  </SidebarHeaderIconButton>
                  {isAdmin() && (
                    <SidebarHeaderIconButton
                      label="New workspace"
                      onClick={(event) => void openNewSession(event.currentTarget, true)}
                    >
                      <FolderPlus />
                    </SidebarHeaderIconButton>
                  )}
                </>
              }
              onNewThread={(event) => void openNewSession(event.currentTarget as HTMLElement)}
              newThreadDisabled={!isAdmin()}
              newThreadShortcutLabel={null}
              newThreadInProjectShortcutLabel={null}
              showNewThreadInProjectHint={false}
              searchInputRef={threadSearchInputRef}
              searchQuery={props.search}
              onSearchQueryChange={props.changeSearch}
              onSearchFocus={() => {}}
              onSearchKeyDown={(event) => {
                if (event.key === "Escape") props.changeSearch("");
                if (event.key === "Enter") (activeThreads[0] ?? workingThreads[0] ?? settledThreads[0])?.run();
              }}
              isSearching={!!props.search}
              searchResultCount={0}
              activeSearchResultIndex={-1}
              onClearSearch={() => props.changeSearch("")}
            />
          </SidebarGroup>
        }
      >
        <SidebarGroup className="flex-1" role="presentation">
          <ul role="presentation" className={cn("relative flex flex-col gap-px", items.length > 0 && "flex-1")}>
            {items}
          </ul>
        </SidebarGroup>
      </SidebarContent>
      <SidebarChromeFooter
        settings={() => document.querySelector<HTMLElement>(".agents-menu summary")?.click()}
        git={props.git}
        usage={props.usage}
        action={props.showCards}
      />
    </nav>
  );
}
