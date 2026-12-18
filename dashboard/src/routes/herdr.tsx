import { createFileRoute, redirect } from "@tanstack/react-router";
import { isAdmin } from "../account";

export const Route = createFileRoute("/herdr")({
  beforeLoad: () => {
    if (!isAdmin()) throw redirect({ to: "/agents" });
  },
  component: () => null,
});
