import { DashboardState } from "./state/DashboardState";
import "./styles/retro-controls.css";
import "./styles/fleet.css";
import "./styles/dashboard.css";
import "./styles/productivity.css";
import "./styles/nodes.css";
import "./styles/quiet.css";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "@tanstack/react-router";
import { makeRouter } from "./router";

const router = makeRouter();
createRoot(document.body).render(
  <DashboardState>
    <RouterProvider router={router} />
  </DashboardState>,
);
