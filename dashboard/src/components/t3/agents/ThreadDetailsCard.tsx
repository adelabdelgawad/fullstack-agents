import type { ReactNode } from "react";
import { ScrollArea } from "../scroll-area";
import { cn } from "../utils";

export function ThreadDetailsCard({ children }: { children: ReactNode }) {
  const card = (
    <div
      className={cn(
        "dropdown-glass isolate contain-paint grid max-h-full grid-rows-[minmax(0,1fr)] overflow-hidden rounded-2xl",
      )}
      data-thread-details-card
    >
      <ScrollArea scrollFade className="min-h-0">
        <div>{children}</div>
      </ScrollArea>
    </div>
  );

  return (
    <aside data-thread-details-panel="inline" aria-label="Session tasks">
      {card}
    </aside>
  );
}
