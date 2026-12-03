"use client";

import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { ChevronRight } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export const ITEM =
  "flex w-full h-auto items-center justify-start gap-2 rounded-md px-2 py-1.5 text-start text-ui font-normal text-fg hover:bg-hover dark:hover:bg-hover aria-expanded:bg-hover focus-visible:bg-hover";
export const POPUP = "absolute z-50 rounded-xl border border-border bg-surface p-1.5 shadow-lg";

export function SubmenuRow({
  label,
  detail,
  open,
  onOpen,
  children,
}: {
  label: string;
  detail?: string;
  open: boolean;
  onOpen: () => void;
  children: ReactNode;
}) {
  return (
    <div className="relative" onMouseEnter={onOpen}>
      <Button
        type="button"
        variant="ghost"
        role="menuitem"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={onOpen}
        onKeyDown={(event) => {
          if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
            event.preventDefault();
            onOpen();
          }
        }}
        className={cn(ITEM, "[&_svg:not([class*='size-'])]:size-3.5", open && "bg-hover")}
      >
        {label}
        <span className="ms-auto flex items-center gap-1 text-fg-secondary">
          {detail}
          <ChevronRight size={14} className="rtl:rotate-180" />
        </span>
      </Button>
      {open ? children : null}
    </div>
  );
}

export function useMenu<Panel extends string>() {
  const [open, setOpen] = useState(false);
  const [panel, setPanel] = useState<Panel | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  const close = (returnFocus: boolean) => {
    setOpen(false);
    setPanel(null);
    if (returnFocus) triggerRef.current?.focus();
  };

  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => {
      if (rootRef.current?.contains(event.target as Node)) return;
      setOpen(false);
      setPanel(null);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      if (panel) setPanel(null);
      else close(true);
      return;
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const scope = (event.target as HTMLElement).closest<HTMLElement>('[role="menu"]');
    const items = Array.from(
      scope?.querySelectorAll<HTMLElement>(
        ':scope > [role^="menuitem"], :scope > div > [role^="menuitem"]',
      ) ?? [],
    );
    const index = items.indexOf(document.activeElement as HTMLElement);
    if (items.length === 0) return;
    event.preventDefault();
    const step = event.key === "ArrowDown" ? 1 : -1;
    items[(index + step + items.length) % items.length]?.focus();
  };

  return {
    open,
    setOpen,
    panel,
    setPanel,
    rootRef,
    triggerRef,
    close,
    onKeyDown,
  };
}
