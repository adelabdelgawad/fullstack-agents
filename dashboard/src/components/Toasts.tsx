import { useAtomValue } from "@effect/atom-react";
import { atoms } from "../state/atoms";
import { goTo, currentPage } from "../navigation";
import type { MouseEvent } from "react";
import { dismissToast, openCard } from "../state";
import type { Toast } from "../state";

export function Toasts() {
  const toasts = useAtomValue(atoms.toasts);
  return (
    <div id="toasts" aria-live="polite">
      {toasts.map((t) => (
        <ToastItem key={t.id} toast={t} />
      ))}
    </div>
  );
}

function ToastItem({ toast }: { toast: Toast }) {
  const handleClick = (e: MouseEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest(".toast-x")) {
      e.stopPropagation();
      dismissToast(toast.id);
      return;
    }
    if (currentPage() === "herdr") goTo("agents");
    if (toast.target) openCard(toast.target);
    dismissToast(toast.id);
  };
  const html = `<button class="toast-x" aria-label="Dismiss notification" title="Dismiss">×</button>${toast.html}`;
  return (
    <div className={`toast ${toast.tone}`.trim()} onClick={handleClick} dangerouslySetInnerHTML={{ __html: html }} />
  );
}
