import { createFileRoute } from "@tanstack/react-router";
import { HistoryView } from "../views/HistoryView";

export const Route = createFileRoute("/history")({ component: HistoryView });
