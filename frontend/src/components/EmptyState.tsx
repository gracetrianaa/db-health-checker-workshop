import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";

import { cn } from "@/lib/utils";

interface EmptyStateProps {
  icon: LucideIcon;
  title: string;
  description: string;
  children?: ReactNode;
  className?: string;
  tone?: "neutral" | "positive";
}

export function EmptyState({ icon: Icon, title, description, children, className, tone = "neutral" }: EmptyStateProps) {
  return (
    <div className={cn("flex flex-col items-center justify-center px-6 py-12 text-center sm:py-14", className)}>
      <div
        className={cn(
          "flex size-12 items-center justify-center rounded-2xl border",
          tone === "positive"
            ? "border-emerald-100 bg-emerald-50 text-emerald-600"
            : "border-slate-200 bg-slate-50 text-slate-500",
        )}
      >
        <Icon className="size-5" aria-hidden="true" />
      </div>
      <h2 className="mt-4 text-sm font-semibold text-slate-900">{title}</h2>
      <p className="mt-1.5 max-w-md text-sm leading-6 text-muted-foreground">{description}</p>
      {children ? <div className="mt-5">{children}</div> : null}
    </div>
  );
}
