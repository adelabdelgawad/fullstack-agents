import { createFileRoute, redirect } from "@tanstack/react-router";
import { isAdmin } from "../account";
import { Sessions } from "../views/sessions/Sessions";

export const Route = createFileRoute("/sessions")({
  beforeLoad: () => {
    if (!isAdmin()) throw redirect({ to: "/agents" });
  },
  component: Sessions,
});
