"use client";

import { useLanguage } from "@/hooks/use-language";
import Link from "next/link";
import { Folder, Plus, Search } from "@/components/icons";
import { Button } from "@/components/ui/button";

const ITEM =
  "flex h-[34px] w-full items-center justify-start gap-2 rounded-lg px-2.5 text-start text-[14px] leading-[22px] font-normal text-fg hover:bg-hover active:bg-hover";

export function SidebarNav({
  collapsed,
  onNavigate,
  onSearch,
}: {
  collapsed: boolean;
  onNavigate: () => void;
  onSearch: () => void;
}) {
  const { t } = useLanguage();
  const label = collapsed ? "md:hidden" : "";
  return (
    <div className={`flex flex-col px-2 pt-2 ${collapsed ? "md:px-2" : ""}`}>
      <Link href="/" onClick={onNavigate} aria-label={t.shell.nav.newChat} className={`${ITEM} ${collapsed ? "md:px-[9px]" : ""}`}>
        <Plus />
        <span className={label}>{t.shell.nav.new}</span>
      </Link>
      <Button
        type="button"
        variant="ghost"
        aria-label={t.shell.nav.searchChats}
        aria-keyshortcuts="Control+K Meta+K"
        onClick={onSearch}
       className={`${ITEM} ${collapsed ? "md:px-[9px]" : ""}`}
      >
        <Search />
        <span className={label}>{t.shell.nav.search}</span>
      </Button>
      <Link href="/projects" onClick={onNavigate} aria-label={t.shell.nav.projects} className={`${ITEM} ${collapsed ? "md:px-[9px]" : ""}`}>
        <Folder />
        <span className={label}>{t.shell.nav.projects}</span>
      </Link>
    </div>
  );
}
