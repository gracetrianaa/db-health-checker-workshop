import { useRoutes, type RouteObject } from "react-router-dom";

import { AppShell } from "@/app/AppShell";
import { HealthChecksPage } from "@/features/health-checks/HealthChecksPage";
import { InventoryPage } from "@/features/inventory/InventoryPage";
import { NotFoundPage } from "@/features/not-found/NotFoundPage";
import { OverviewPage } from "@/features/overview/OverviewPage";
import { SettingsPage } from "@/features/settings/SettingsPage";

export const appRoutes: RouteObject[] = [
  {
    path: "/",
    element: <AppShell />,
    children: [
      { index: true, element: <OverviewPage /> },
      { path: "inventory", element: <InventoryPage /> },
      { path: "health-checks", element: <HealthChecksPage /> },
      { path: "settings", element: <SettingsPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];

export function AppRoutes() {
  return useRoutes(appRoutes);
}
