import type { HealthStatus } from "@/api/types";
import { cn } from "@/lib/utils";

const STATUS_STYLES: Record<HealthStatus, { label: string; className: string; dotClassName: string }> = {
  HEALTHY: {
    label: "Healthy",
    className: "border-emerald-200 bg-emerald-50 text-emerald-700",
    dotClassName: "bg-emerald-500",
  },
  WARNING: {
    label: "Warning",
    className: "border-amber-200 bg-amber-50 text-amber-800",
    dotClassName: "bg-amber-500",
  },
  CRITICAL: {
    label: "Critical",
    className: "border-red-200 bg-red-50 text-red-700",
    dotClassName: "bg-red-500",
  },
  UNKNOWN: {
    label: "Unknown",
    className: "border-slate-300 border-dashed bg-slate-50 text-slate-600",
    dotClassName: "bg-slate-400",
  },
  NOT_APPLICABLE: {
    label: "Not applicable",
    className: "border-slate-200 bg-white text-slate-500",
    dotClassName: "bg-slate-300",
  },
};

interface StatusBadgeProps {
  status: HealthStatus;
  className?: string;
}

export function StatusBadge({ status, className }: StatusBadgeProps) {
  const style = STATUS_STYLES[status];

  return (
    <span
      className={cn(
        "inline-flex w-fit shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        style.className,
        className,
      )}
    >
      <span className={cn("size-1.5 rounded-full", style.dotClassName)} aria-hidden="true" />
      {style.label}
    </span>
  );
}
