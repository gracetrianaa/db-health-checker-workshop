import { Activity } from "lucide-react";

import { EmptyState } from "@/components/EmptyState";
import { Card, CardContent } from "@/components/ui/card";

export function HealthChecksPage() {
  return (
    <div className="space-y-6">
      <p className="max-w-2xl text-sm leading-6 text-muted-foreground">
        Review the history of simulated health-check runs and the individual results behind each status.
      </p>
      <Card>
        <CardContent className="p-0 sm:p-0">
          <EmptyState
            icon={Activity}
            title="No health checks recorded"
            description="Scheduled and manual simulated checks will appear here once monitoring profiles are active."
          />
        </CardContent>
      </Card>
    </div>
  );
}
