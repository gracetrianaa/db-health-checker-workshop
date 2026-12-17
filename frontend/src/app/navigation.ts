import { Activity, Database, LayoutDashboard, Settings, type LucideIcon } from "lucide-react";

export interface NavItem {
  to: string;
  label: string;
  description: string;
  icon: LucideIcon;
  end?: boolean;
}

export const navItems: NavItem[] = [
  {
    to: "/",
    label: "Overview",
    description: "Estate health at a glance",
    icon: LayoutDashboard,
    end: true,
  },
  {
    to: "/inventory",
    label: "Database Inventory",
    description: "Registered PostgreSQL targets",
    icon: Database,
  },
  {
    to: "/health-checks",
    label: "Health Checks",
    description: "Run history and diagnostic results",
    icon: Activity,
  },
  {
    to: "/settings",
    label: "Settings",
    description: "Monitoring defaults and thresholds",
    icon: Settings,
  },
];

export interface PageMeta {
  title: string;
  description: string;
}

export function getPageMeta(pathname: string): PageMeta {
  if (pathname === "/") {
    return { title: "Overview", description: navItems[0].description };
  }

  const match = navItems.find((item) => item.to !== "/" && (pathname === item.to || pathname.startsWith(`${item.to}/`)));
  if (match) {
    return { title: match.label, description: match.description };
  }

  return { title: "Page not found", description: "The requested page does not exist." };
}
