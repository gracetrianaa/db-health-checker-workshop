import { useEffect, useState } from "react";
import { AlertTriangle, Loader2 } from "lucide-react";

import { api, ApiError } from "@/api/client";
import { invalidateInventory } from "@/api/queries";
import type { DatabaseProfile } from "@/api/types";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useQueryClient } from "@tanstack/react-query";

import { ENVIRONMENT_LABELS } from "./labels";

interface DeleteDatabaseDialogProps {
  profile: DatabaseProfile | null;
  onOpenChange: (open: boolean) => void;
  onDeleted: () => void;
}

export function DeleteDatabaseDialog({ profile, onOpenChange, onDeleted }: DeleteDatabaseDialogProps) {
  const queryClient = useQueryClient();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (profile) {
      setSubmitting(false);
      setError(null);
    }
  }, [profile]);

  async function handleDelete() {
    if (!profile) {
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await api.deleteDatabase(profile.id);
      await invalidateInventory(queryClient);
      onDeleted();
    } catch (caught) {
      if (caught instanceof ApiError) {
        setError(caught.message);
      } else {
        setError("The database profile could not be deleted. Try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog open={profile !== null} onOpenChange={(next) => (submitting ? undefined : onOpenChange(next))}>
      <DialogContent className="max-w-md" closeLabel="Close delete confirmation">
        <DialogHeader>
          <div className="flex size-10 items-center justify-center rounded-full bg-red-50 text-red-600">
            <AlertTriangle className="size-5" aria-hidden="true" />
          </div>
          <DialogTitle>Delete database profile?</DialogTitle>
          <DialogDescription>
            <span className="font-medium text-slate-800">{profile?.name}</span> will be removed from the inventory.
            Its record is archived rather than permanently erased so audit references stay intact. This action cannot
            be undone from the UI.
          </DialogDescription>
        </DialogHeader>

        {profile ? (
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 rounded-lg border border-slate-200 bg-slate-50/70 px-3.5 py-3 text-sm">
            <dt className="text-muted-foreground">Target</dt>
            <dd className="truncate font-mono text-xs leading-5 text-slate-800">
              {profile.host}:{profile.port}/{profile.databaseName}
            </dd>
            <dt className="text-muted-foreground">Environment</dt>
            <dd className="text-slate-800">{ENVIRONMENT_LABELS[profile.environment]}</dd>
          </dl>
        ) : null}

        {error ? (
          <p
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-800"
          >
            {error}
          </p>
        ) : null}

        <DialogFooter className="border-t border-border/70 pt-4">
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)} disabled={submitting}>
            Cancel
          </Button>
          <Button type="button" variant="destructive" onClick={() => void handleDelete()} disabled={submitting}>
            {submitting ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : null}
            {submitting ? "Deleting…" : "Delete database"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
