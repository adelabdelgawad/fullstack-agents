"use client";

import { format } from "@/lib/i18n/dictionary";
import { useLanguage } from "@/hooks/use-language";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, LogOut, Settings, Shield } from "@/components/icons";
import { MenuPopup, MenuSeparator, anchorOf, type Anchor } from "@/components/sidebar/chat-menu";
import { Button } from "@/components/ui/button";
import { usageRingClass, useDailyUsage } from "@/components/usage/daily-usage";
import { logout } from "@/lib/auth/actions";
import type { UserDto } from "@/lib/types/api";

const ITEM =
  "flex h-8 w-full items-center gap-2 rounded-md px-2 text-start text-ui text-fg hover:bg-hover focus-visible:bg-hover";
const MENU_WIDTH = 256;

function initial(user: UserDto): string {
  return (user.displayName || user.username).trim().charAt(0).toUpperCase();
}

export function UserMenu({ user, compact }: { user: UserDto; compact: boolean }) {
  const { t } = useLanguage();
  const router = useRouter();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [anchor, setAnchor] = useState<Anchor | null>(null);
  const name = user.displayName || user.username;
  const role = user.role === "admin" ? t.shell.userMenu.administrator : t.shell.userMenu.user;
  const close = () => setAnchor(null);
  const { percent } = useDailyUsage();
  const ring = compact && percent !== null ? usageRingClass(percent) : "";
  const usageTitle = compact && percent !== null ? format(t.shell.userMenu.dailyUsagePercent, { percent }) : undefined;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.shiftKey && event.code === "Comma") {
        event.preventDefault();
        router.push("/settings");
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [router]);

  return (
    <div className={`flex h-[52px] shrink-0 items-center px-2 ${compact ? "md:px-2" : ""}`}>
      <Button
        ref={triggerRef}
        type="button"
        variant="ghost"
        aria-haspopup="menu"
        aria-expanded={anchor !== null}
        aria-label={format(t.shell.userMenu.accountMenuForName, { name })}
        onClick={() => setAnchor((current) => (current ? null : anchorOf(triggerRef.current)))}
       className={`flex h-10 w-full justify-start gap-2 rounded-lg px-2.5 text-start font-normal text-ui text-fg hover:bg-hover aria-expanded:bg-transparent ${compact ? "md:px-1.5" : ""}`}
      >
        <span
          aria-hidden="true"
          title={usageTitle}
         className={`flex size-6 shrink-0 items-center justify-center rounded-full bg-accent text-caption font-medium text-on-accent ${ring}`}
        >
          {initial(user)}
        </span>
        <span className={`flex min-w-0 flex-1 items-baseline gap-1 ${compact ? "md:hidden" : ""}`}>
          <span className="truncate text-[14px] leading-5 text-fg">{name}</span>
          <span className="shrink-0 text-[14px] leading-5 text-fg-muted">· {role}</span>
        </span>
        <span className={`text-fg-muted ${compact ? "md:hidden" : ""}`}>
          <ChevronDown size={12} />
        </span>
      </Button>
      {anchor ? (
        <MenuPopup label={t.shell.userMenu.account} anchor={anchor} anchorRef={triggerRef} onClose={close} above width={MENU_WIDTH}>
          <p className="truncate px-2 py-1 text-caption text-fg-muted">{user.email ?? user.username}</p>
          <div className="flex items-center gap-2 px-2 py-1">
            <span className="min-w-0 flex-1">
              <span className="block truncate text-ui text-fg">Andalusia Group</span>
              <span className="block text-caption text-fg-muted">{role}</span>
            </span>
            <Check size={16} className="text-fg" />
          </div>
          <MenuSeparator />
          <Link href="/settings" role="menuitem" tabIndex={-1} onClick={close} className={ITEM}>
            <Settings size={16} className="text-fg-muted" />
            <span className="flex-1">{t.shell.userMenu.settings}</span>
            <span className="text-caption text-fg-muted">Ctrl+Shift+,</span>
          </Link>
          {user.role === "admin" ? (
            <Link href="/admin/users" role="menuitem" tabIndex={-1} onClick={close} className={ITEM}>
              <Shield size={16} className="text-fg-muted" />
              {t.shell.userMenu.adminPanel}
            </Link>
          ) : null}
          <MenuSeparator />
          <form action={logout}>
            <Button type="submit" variant="ghost" role="menuitem" tabIndex={-1} className={`${ITEM} justify-start font-normal`}>
              <LogOut size={16} className="text-fg-muted" />
              {t.shell.userMenu.logOut}
            </Button>
          </form>
        </MenuPopup>
      ) : null}
    </div>
  );
}
