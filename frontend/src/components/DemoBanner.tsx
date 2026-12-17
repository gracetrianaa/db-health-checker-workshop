import { FlaskConical } from "lucide-react";

import { useHealthQuery } from "@/api/queries";

export function DemoBanner() {
  const healthQuery = useHealthQuery();
  if (!healthQuery.data?.mockMode) {
    return null;
  }

  return (
    <div role="status" className="border-b border-amber-200/80 bg-amber-50/80">
      <div className="mx-auto flex max-w-[1440px] items-start gap-2.5 px-4 py-2.5 sm:px-6 lg:px-8">
        <FlaskConical className="mt-0.5 size-4 shrink-0 text-amber-700" aria-hidden="true" />
        <p className="text-sm leading-5 text-amber-950">
          <span className="font-semibold tracking-wide">DEMO MODE</span>
          <span className="mx-1.5 text-amber-700/60" aria-hidden="true">
            &middot;
          </span>
          Demo profiles and health-check results are simulated. Mock database profiles are fictional and never
          contacted; live profiles only connect when you run Test Connection.
        </p>
      </div>
    </div>
  );
}
