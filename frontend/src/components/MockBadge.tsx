import { FlaskConical } from "lucide-react";

import { cn } from "@/lib/utils";

interface MockBadgeProps {
  className?: string;
  label?: string;
}

export function MockBadge({ className, label = "Mock" }: MockBadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex w-fit shrink-0 items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold tracking-[0.08em] text-amber-800 uppercase",
        className,
      )}
    >
      <FlaskConical className="size-3" aria-hidden="true" />
      {label}
    </span>
  );
}
