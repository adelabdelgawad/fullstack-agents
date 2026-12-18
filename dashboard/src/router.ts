import { createRouter } from "@tanstack/react-router";
import { history } from "./navigation";
import { routeTree } from "./routeTree.gen";
import { closePanel } from "./state";

export function makeRouter() {
  const router = createRouter({ routeTree, history, basepath: "/next" });
  router.subscribe("onBeforeNavigate", ({ pathChanged }) => {
    if (pathChanged) closePanel();
  });

  return router;
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof makeRouter>;
  }
}
