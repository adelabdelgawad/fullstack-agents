import { createRootRoute } from "@tanstack/react-router";
import { AgentsView } from "../views/AgentsView";
import { App } from "../App";

export const Route = createRootRoute({ component: App, notFoundComponent: AgentsView });
