import { SlidersHorizontal } from "lucide-react";

import { EmptyState } from "@/components/EmptyState";
import { Card, CardContent } from "@/components/ui/card";

export function SettingsPage() {
  return (
    <div className="space-y-6">
      <p className="max-w-2xl text-sm leading-6 text-muted-foreground">
        Configure monitoring intervals, health thresholds, and history retention for the Sentinel workspace.
      </p>
      <Card>
        <CardContent className="p-0 sm:p-0">
          <EmptyState
            icon={SlidersHorizontal}
            title="No settings available yet"
            description="Monitoring intervals, thresholds, and retention controls will appear here when the monitoring engine is enabled."
          />
        </CardContent>
      </Card>
    </div>
  );
}
