"use client";

import { useLanguage } from "@/hooks/use-language";
import { useEffect, useMemo, useRef, useState } from "react";
import { PanelLeft as DesktopPanelLeft } from "lucide-react";
import { useConversations } from "@/components/chat/chat-provider";
import { ChatRow } from "@/components/sidebar/chat-row";
import { GroupsSection } from "@/components/sidebar/groups";
import { SidebarNav } from "@/components/sidebar/nav";
import { SearchDialog } from "@/components/sidebar/search-dialog";
import { Section } from "@/components/sidebar/section";
import { useSidebarPeek } from "@/components/sidebar/sidebar-peek";
import { PanelLeft } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { DailyUsageBar } from "@/components/usage/daily-usage";
import { UserMenu } from "@/components/user-menu";
import { CHATS_SHOWN, sortGroups, splitSections } from "@/lib/chat/sidebar";
import type { UserDto } from "@/lib/types/api";

const ICON_BUTTON = "inline-flex size-8 items-center justify-center rounded-lg text-fg-muted hover:bg-hover";

export function Sidebar({ user }: { user: UserDto }) {
  const { t } = useLanguage();
  const { conversations, groups } = useConversations();
  const [collapsed, setCollapsed] = useState(false);
  const peek = useSidebarPeek(collapsed);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [searching, setSearching] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const sections = useMemo(() => splitSections(conversations), [conversations]);
  const sortedGroups = useMemo(() => sortGroups(groups), [groups]);
  const hideWhenCollapsed = collapsed && !peek.open ? "md:hidden" : "";
  const closeDrawer = () => setDrawerOpen(false);
  const visibleChats = showAll ? sections.chats : sections.chats.slice(0, CHATS_SHOWN);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && !event.shiftKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearching(true);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <>
      <Button
        type="button"
        variant="ghost"
        aria-label={t.shell.sidebar.openSidebar}
        aria-expanded={drawerOpen}
        aria-controls="app-sidebar"
        onClick={() => setDrawerOpen(true)}
       className={`${ICON_BUTTON} fixed top-3 start-3 z-20 bg-surface px-0 md:hidden`}
      >
        <PanelLeft className="rtl:rotate-180" />
      </Button>
      {drawerOpen ? (
        <div aria-hidden="true" onClick={closeDrawer} className="fixed inset-0 z-30 bg-fg/30 md:hidden" />
      ) : null}
      <div className={`relative hidden md:block md:shrink-0 ${collapsed ? "md:w-rail" : "md:w-sidebar"}`} />
      <aside
        id="app-sidebar"
        aria-label={t.shell.sidebar.sidebar}
        onPointerEnter={peek.enter}
        onPointerLeave={peek.leave}
        onFocusCapture={peek.enter}
        onBlurCapture={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget)) peek.close();
        }}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            if (peek.open) toggleRef.current?.focus();
            peek.close();
            closeDrawer();
          }
        }}
       className={`fixed inset-y-0 start-0 z-40 flex w-sidebar max-w-[85vw] flex-col antialiased border-e border-border bg-sidebar transition-transform motion-reduce:transition-none md:transition-none md:max-w-none md:translate-x-0 rtl:md:translate-x-0 ${
          drawerOpen ? "translate-x-0" : "-translate-x-full rtl:translate-x-full"
        } ${collapsed && !peek.open ? "md:w-rail md:border-e-0 md:bg-transparent" : "md:w-sidebar"} ${peek.open ? "md:shadow-popover" : ""}`}
      >
        <div className="flex h-12 shrink-0 items-center gap-2 px-3 md:pointer-events-none md:w-sidebar">
          <div className="order-2 ms-auto flex items-center md:pointer-events-auto md:order-none md:ms-0">
            <Button
              type="button"
              variant="ghost"
              aria-label={t.shell.sidebar.closeSidebar}
              aria-expanded={drawerOpen}
              aria-controls="app-sidebar"
              onClick={closeDrawer}
             className={`${ICON_BUTTON} px-0 md:hidden`}
            >
              <PanelLeft className="rtl:rotate-180" />
            </Button>
            <Button
              type="button"
              variant="ghost"
              aria-label={collapsed ? t.shell.sidebar.expandSidebar : t.shell.sidebar.collapseSidebar}
              ref={toggleRef}
              aria-expanded={!collapsed}
              aria-controls="app-sidebar"
              onClick={() => {
                peek.close();
                setCollapsed((value) => !value);
              }}
             className={`${ICON_BUTTON} hidden px-0 dark:hover:bg-hover md:inline-flex`}
            >
              <DesktopPanelLeft size={20} strokeWidth={1.5} aria-hidden="true" className="rtl:rotate-180" />
            </Button>
          </div>
          <span className={`font-serif text-xl font-medium text-fg ${collapsed && !peek.open ? "md:invisible" : ""}`}>Andalusia Assist</span>
        </div>
        <div className={hideWhenCollapsed}>
          <SidebarNav
            collapsed={false}
            onNavigate={closeDrawer}
            onSearch={() => {
              closeDrawer();
              setSearching(true);
            }}
          />
        </div>
        <nav aria-label={t.shell.sidebar.conversations} className={`min-h-0 flex-1 overflow-y-auto px-2 pb-2 ${hideWhenCollapsed}`}>
          {sections.pinned.length > 0 ? (
            <Section name="pinned" title={t.shell.sidebar.pinned}>
              <ul className="flex flex-col">
                {sections.pinned.map((chat) => (
                  <ChatRow key={chat.id} conversation={chat} onNavigate={closeDrawer} />
                ))}
              </ul>
            </Section>
          ) : null}
          <GroupsSection groups={sortedGroups} byGroup={sections.byGroup} onNavigate={closeDrawer} />
          <Section name="chats" title={t.shell.sidebar.chats}>
            {sections.chats.length === 0 ? (
              <p className="px-2.5 py-1 text-caption text-fg-muted">{t.shell.sidebar.noConversationsYet}</p>
            ) : null}
            <ul className="flex flex-col">
              {visibleChats.map((chat) => (
                <ChatRow key={chat.id} conversation={chat} onNavigate={closeDrawer} />
              ))}
            </ul>
            {!showAll && sections.chats.length > CHATS_SHOWN ? (
              <Button
                type="button"
                variant="ghost"
                onClick={() => setShowAll(true)}
               className="flex h-[34px] w-full justify-start rounded-lg pe-2.5 ps-[36px] text-start text-[14px] leading-[22px] font-normal text-fg-muted hover:bg-hover hover:text-fg-muted"
              >
                {t.shell.sidebar.viewAll}
              </Button>
            ) : null}
          </Section>
        </nav>
        <div className={`md:border-t border-border ${hideWhenCollapsed}`}>
          <DailyUsageBar compact={false} />
          <UserMenu user={user} compact={false} />
        </div>
      </aside>
      {searching ? <SearchDialog onClose={() => setSearching(false)} /> : null}
    </>
  );
}
