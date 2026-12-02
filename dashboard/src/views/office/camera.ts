import { useCallback, useRef, type PointerEvent, type RefObject } from "react";
import type { Office, OfficeEmployee, PlacedDesk } from "./model";

/** How far the floor can be magnified: the layout is drawn that many times the viewport, and the view scrolls. */
export const MAGNIFY = [1, 1.5, 2, 3];

/** Agents whose name (or the CTO's person) contains every word of the query, leaders first. */
export function findAgents(employees: OfficeEmployee[], query: string, limit = 8): OfficeEmployee[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const rank = { lead: 0, worker: 1, helper: 2 } as const;
  return employees
    .filter((employee) => {
      const text = `${employee.person || ""} ${employee.name}`.toLowerCase();
      return words.every((word) => text.includes(word));
    })
    .sort((a, b) => rank[a.role] - rank[b.role] || a.name.localeCompare(b.name))
    .slice(0, limit);
}

/** The team an agent sits in, so the view can zoom to it. */
export function teamOf(office: Office, id: string): string | null {
  return office.teams.find((team) => team.employees.some((employee) => employee.id === id))?.key ?? null;
}

/** The scroll position that puts a desk in the middle of the viewport; `offset` is the canvas's place in the scroller. */
export function scrollTarget(
  desk: Pick<PlacedDesk, "x" | "y" | "scale">,
  offset: { left: number; top: number },
  viewport: { width: number; height: number },
): { left: number; top: number } {
  const centre = { x: desk.x + 28 * desk.scale, y: desk.y + 30 * desk.scale };
  return {
    left: Math.max(0, Math.round(offset.left + centre.x - viewport.width / 2)),
    top: Math.max(0, Math.round(offset.top + centre.y - viewport.height / 2)),
  };
}

const DRAG_PX = 4;

/** Drag the floor to pan its scroller. A drag that moved swallows the click that ends it (`dragged`). */
export function usePan(scroller: RefObject<HTMLElement>) {
  const drag = useRef<{ x: number; y: number; left: number; top: number; moved: boolean } | null>(null);
  const moved = useRef(false);
  const onPointerDown = useCallback(
    (event: PointerEvent<HTMLElement>) => {
      const box = scroller.current;
      if (!box || event.button !== 0) return;
      moved.current = false;
      drag.current = { x: event.clientX, y: event.clientY, left: box.scrollLeft, top: box.scrollTop, moved: false };
    },
    [scroller],
  );
  const onPointerMove = useCallback(
    (event: PointerEvent<HTMLElement>) => {
      const box = scroller.current;
      const start = drag.current;
      if (!box || !start) return;
      const dx = event.clientX - start.x;
      const dy = event.clientY - start.y;
      if (!start.moved && Math.hypot(dx, dy) < DRAG_PX) return;
      if (!start.moved) event.currentTarget.setPointerCapture?.(event.pointerId);
      start.moved = true;
      moved.current = true;
      box.scrollLeft = start.left - dx;
      box.scrollTop = start.top - dy;
    },
    [scroller],
  );
  const onPointerUp = useCallback(() => {
    drag.current = null;
  }, []);
  const dragged = useCallback(() => {
    const was = moved.current;
    moved.current = false;
    return was;
  }, []);
  return { handlers: { onPointerDown, onPointerMove, onPointerUp, onPointerCancel: onPointerUp }, dragged };
}
