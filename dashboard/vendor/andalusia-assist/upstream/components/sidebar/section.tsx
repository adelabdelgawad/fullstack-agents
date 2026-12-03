"use client";

import { ChevronDown } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { useId, useSyncExternalStore, type ReactNode } from "react";

const listeners = new Set<() => void>();

function storageKey(name: string): string {
  return `aa_sidebar_${name}`;
}

function readOpen(name: string): boolean {
  try {
    return localStorage.getItem(storageKey(name)) !== "0";
  } catch {
    return true;
  }
}

function writeOpen(name: string, open: boolean): void {
  try {
    localStorage.setItem(storageKey(name), open ? "1" : "0");
  } catch {
    // Storage may be blocked; the section still toggles for this session.
  }
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function Section({
  name,
  title,
  action,
  children,
}: {
  name: string;
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  const bodyId = useId();
  const open = useSyncExternalStore(
    subscribe,
    () => readOpen(name),
    () => true,
  );

  return (
    <section className="mt-4 first:mt-5">
      <div className="flex h-8 items-center justify-between">
        <Button
          type="button"
          variant="ghost"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={() => writeOpen(name, !open)}
         className="flex h-8 flex-1 justify-start gap-1 rounded-lg px-2.5 text-start text-[13px] leading-[18px] font-medium text-fg-secondary hover:bg-transparent hover:text-fg aria-expanded:bg-transparent aria-expanded:text-fg-secondary"
        >
          {title}
          <ChevronDown size={12} className={`text-fg-muted transition-transform ${open ? "" : "-rotate-90 rtl:rotate-90"}`} />
        </Button>
        {action}
      </div>
      <div id={bodyId} hidden={!open}>
        {children}
      </div>
    </section>
  );
}
