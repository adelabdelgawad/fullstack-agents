import { createFileRoute } from "@tanstack/react-router";
import { CtoView } from "../views/CtoView";

export const Route = createFileRoute("/cto")({ component: CtoView });
