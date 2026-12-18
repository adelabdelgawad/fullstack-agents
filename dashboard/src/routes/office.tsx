import { createFileRoute } from "@tanstack/react-router";
import { OfficeView } from "../views/OfficeView";

export const Route = createFileRoute("/office")({ component: OfficeView });
