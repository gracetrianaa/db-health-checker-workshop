import { ChevronRight, Menu } from "lucide-react";
import { useLocation } from "react-router-dom";

import { useHealthQuery } from "@/api/queries";
import { getPageMeta } from "@/app/navigation";
import { MockBadge } from "@/components/MockBadge";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { getAppEnvironment } from "@/lib/env";
import { cn } from "@/lib/utils";

const ENVIRONMENT_STYLES: Record<string, { pill: string; dot: string }> = {
  production: { pill: "border-rose-200 bg-rose-50 text-rose-700", dot: "bg-rose-500" },
  staging: { pill: "border-amber-200 bg-amber-50 text-amber-800", dot: "bg-amber-500" },
  uat: { pill: "border-amber-200 bg-amber-50 text-amber-800", dot: "bg-amber-500" },
  development: { pill: "border-sky-200 bg-sky-50 text-sky-700", dot: "bg-sky-500" },
  test: { pill: "border-violet-200 bg-violet-50 text-violet-700", dot: "bg-violet-500" },
};

interface TopbarProps {
  onOpenMobileNav: () => void;
}

export function Topbar({ onOpenMobileNav }: TopbarProps) {
  const location = useLocation();
  const meta = getPageMeta(location.pathname);
  const environment = getAppEnvironment();
  const healthQuery = useHealthQuery();
  const demoMode = healthQuery.data?.mockMode === true;
  const environmentStyle = ENVIRONMENT_STYLES[environment.key] ?? {
    pill: "border-slate-200 bg-slate-50 text-slate-700",
    dot: "bg-slate-400",
  };

  return (
    <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center gap-3 border-b border-slate-200/80 bg-white/95 px-4 backdrop-blur supports-[backdrop-filter]:bg-white/85 sm:px-6 lg:px-8">
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="lg:hidden"
        onClick={onOpenMobileNav}
        aria-label="Open navigation"
      >
        <Menu className="size-5" />
      </Button>

      <div className="min-w-0 flex-1">
        <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-[11px] font-medium text-muted-foreground">
          <span className="hidden sm:inline">DB Sentinel</span>
          <ChevronRight className="hidden size-3 sm:inline" aria-hidden="true" />
          <span className="truncate text-slate-600">{meta.title}</span>
        </nav>
        <h1 className="truncate text-lg font-semibold tracking-tight text-slate-900">{meta.title}</h1>
      </div>

      <div className="flex items-center gap-2 sm:gap-3">
        {demoMode ? <MockBadge className="hidden sm:inline-flex" /> : null}
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium whitespace-nowrap",
            environmentStyle.pill,
          )}
          title="Application environment"
        >
          <span className={cn("size-1.5 rounded-full", environmentStyle.dot)} aria-hidden="true" />
          {environment.label}
        </span>

        <div className="hidden h-8 w-px bg-border sm:block" aria-hidden="true" />

        <div className="flex items-center gap-2.5" aria-label="Signed-in user placeholder">
          <Avatar className="size-8 border border-slate-200">
            <AvatarFallback className="bg-slate-100 text-[11px] font-semibold text-slate-600">PE</AvatarFallback>
          </Avatar>
          <div className="hidden leading-tight md:block">
            <p className="text-xs font-semibold text-slate-800">Platform Engineer</p>
            <p className="text-[11px] text-muted-foreground">Platform Engineering</p>
          </div>
        </div>
      </div>
    </header>
  );
}
