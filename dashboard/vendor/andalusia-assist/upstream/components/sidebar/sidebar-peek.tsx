"use client";

import { useEffect, useRef, useState } from "react";

export function useSidebarPeek(collapsed: boolean) {
  const [open, setOpen] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cancelLeave = () => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
  };
  const close = () => {
    cancelLeave();
    setOpen(false);
  };
  const enter = () => {
    cancelLeave();
    if (collapsed && window.matchMedia("(min-width: 768px)").matches) setOpen(true);
  };
  const leave = () => {
    cancelLeave();
    timer.current = setTimeout(() => setOpen(false), 150);
  };

  useEffect(() => () => {
    if (timer.current !== null) clearTimeout(timer.current);
  }, []);

  return { open: collapsed && open, enter, leave, close };
}
