import { createFileRoute, redirect } from "@tanstack/react-router";
import { pages } from "../navigation";

export const Route = createFileRoute("/")({
  beforeLoad: ({ location }) => {
    let last = "agents";
    try {
      last = localStorage.getItem("fsa-view") ?? last;
    } catch {
      /* storage unavailable */
    }
    const page = pages.find((name) => name === last) ?? "agents";
    throw redirect({ to: `/${page}`, replace: true, search: location.search, hash: location.hash });
  },
});
