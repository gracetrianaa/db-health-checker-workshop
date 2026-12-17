import { Compass } from "lucide-react";
import { Link } from "react-router-dom";

import { EmptyState } from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

export function NotFoundPage() {
  return (
    <Card>
      <CardContent className="p-0 sm:p-0">
        <EmptyState
          icon={Compass}
          title="Page not found"
          description="The page you requested does not exist or has moved. Use the navigation to return to a monitored view."
        >
          <Button asChild size="sm">
            <Link to="/">Back to overview</Link>
          </Button>
        </EmptyState>
      </CardContent>
    </Card>
  );
}
