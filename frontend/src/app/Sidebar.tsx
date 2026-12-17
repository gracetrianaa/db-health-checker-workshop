import { NavLink, Link } from "react-router-dom";
import { Database, FlaskConical, Radio } from "lucide-react";

import { useHealthQuery } from "@/api/queries";
import { navItems } from "@/app/navigation";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

function Brand() {
  return (
    <Link to="/" className="flex items-center gap-3 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-sidebar-primary">
      <span className="relative flex size-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-blue-800 shadow-lg shadow-blue-950/30">
        <Database className="size-[18px] text-white" aria-hidden="true" />
        <span className="absolute -right-0.5 -bottom-0.5 size-2.5 rounded-full border-2 border-sidebar bg-emerald-400" aria-hidden="true" />
      </span>
      <span className="min-w-0">
        <span className="block text-[15px] font-semibold tracking-tight text-white">DB Sentinel</span>
        <span className="block text-[10px] font-medium tracking-[0.16em] text-sidebar-muted uppercase">Platform Engineering</span>
      </span>
    </Link>
  );
}

interface SidebarContentProps {
  onNavigate?: () => void;
}

export function SidebarContent({ onNavigate }: SidebarContentProps) {
  const healthQuery = useHealthQuery();
  const demoMode = healthQuery.data?.mockMode === true;

  return (
    <div className="flex h-full flex-col bg-sidebar text-sidebar-foreground">
      <div className="flex h-16 shrink-0 items-center border-b border-sidebar-border px-5">
        <Brand />
      </div>

      <div className="px-4 pt-6 pb-2 text-[10px] font-semibold tracking-[0.18em] text-sidebar-muted uppercase">
        Monitoring
      </div>
      <nav aria-label="Primary navigation" className="flex-1 space-y-1 px-3">
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={onNavigate}
              className={({ isActive }) =>
                cn(
                  "group relative flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-sidebar-primary",
                  isActive
                    ? "bg-sidebar-accent text-white shadow-sm"
                    : "text-sidebar-foreground/75 hover:bg-sidebar-accent/60 hover:text-white",
                )
              }
            >
              {({ isActive }) => (
                <>
                  <span
                    className={cn(
                      "absolute inset-y-2 left-0 w-0.5 rounded-full bg-sidebar-primary transition-opacity",
                      isActive ? "opacity-100" : "opacity-0",
                    )}
                    aria-hidden="true"
                  />
                  <Icon
                    className={cn(
                      "size-[18px] shrink-0 transition-colors",
                      isActive ? "text-sidebar-primary" : "text-sidebar-muted group-hover:text-sidebar-foreground",
                    )}
                    aria-hidden="true"
                  />
                  <span className="truncate">{item.label}</span>
                </>
              )}
            </NavLink>
          );
        })}
      </nav>

      <div className="space-y-4 p-4">
        <div className="rounded-xl border border-sidebar-border bg-sidebar-accent/40 p-3.5">
          {demoMode ? (
            <>
              <div className="flex items-center gap-2 text-xs font-semibold text-white">
                <FlaskConical className="size-3.5 text-amber-300" aria-hidden="true" />
                Demo workspace
              </div>
              <p className="mt-1.5 text-xs leading-5 text-sidebar-muted">
                Demo profiles and health-check results are simulated and read-only. Live profiles only connect when
                you run Test Connection.
              </p>
            </>
          ) : (
            <>
              <div className="flex items-center gap-2 text-xs font-semibold text-white">
                <Radio className="size-3.5 text-emerald-300" aria-hidden="true" />
                Live inventory
              </div>
              <p className="mt-1.5 text-xs leading-5 text-sidebar-muted">
                Registered PostgreSQL profiles are stored in the Sentinel database. Connections run only on Test
                Connection and follow the backend connection policy.
              </p>
            </>
          )}
        </div>
        <p className="px-1 text-[11px] text-sidebar-muted/80">v0.2.0 &middot; PostgreSQL inventory</p>
      </div>
    </div>
  );
}

interface MobileSidebarProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function MobileSidebar({ open, onOpenChange }: MobileSidebarProps) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side="left"
        className="w-72 max-w-[85vw] gap-0 border-sidebar-border bg-sidebar p-0 text-sidebar-foreground [&>button]:text-sidebar-foreground/70 [&>button]:hover:bg-sidebar-accent [&>button]:hover:text-white"
      >
        <SheetTitle className="sr-only">Navigation</SheetTitle>
        <SheetDescription className="sr-only">Primary navigation for DB Sentinel</SheetDescription>
        <SidebarContent onNavigate={() => onOpenChange(false)} />
      </SheetContent>
    </Sheet>
  );
}
