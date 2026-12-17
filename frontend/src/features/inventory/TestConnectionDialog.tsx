import type { ReactNode } from "react";
import { CheckCircle2, Clock, DatabaseZap, FlaskConical, Loader2, XCircle } from "lucide-react";

import type { ConnectionTestResult, DatabaseProfile } from "@/api/types";
import { MockBadge } from "@/components/MockBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

export type TestDialogState =
  | { profile: DatabaseProfile; status: "running" }
  | { profile: DatabaseProfile; status: "result"; result: ConnectionTestResult }
  | { profile: DatabaseProfile; status: "error"; message: string };

interface TestConnectionDialogProps {
  state: TestDialogState | null;
  onClose: () => void;
}

function DetailRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 px-4 py-2.5">
      <dt className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{label}</dt>
      <dd className="min-w-0 text-right text-sm font-medium break-words text-slate-800">{children}</dd>
    </div>
  );
}

function ResultBody({ profile, result }: { profile: DatabaseProfile; result: ConnectionTestResult }) {
  const simulated = result.simulated || result.dataSource === "mock";
  return (
    <div className="space-y-4">
      <div
        className={cn(
          "flex items-start gap-3 rounded-lg border px-3.5 py-3",
          result.success
            ? "border-emerald-200 bg-emerald-50 text-emerald-900"
            : "border-red-200 bg-red-50 text-red-900",
        )}
      >
        {result.success ? (
          <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-emerald-600" aria-hidden="true" />
        ) : (
          <XCircle className="mt-0.5 size-5 shrink-0 text-red-600" aria-hidden="true" />
        )}
        <div className="min-w-0">
          <p className="text-sm font-semibold">{result.success ? "Connection successful" : "Connection failed"}</p>
          <p className="mt-0.5 text-xs leading-5 opacity-80">
            {profile.host}:{profile.port}/{profile.databaseName} as {profile.username}
          </p>
        </div>
      </div>

      {simulated ? (
        <div className="flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs leading-5 text-amber-950">
          <FlaskConical className="mt-0.5 size-3.5 shrink-0 text-amber-700" aria-hidden="true" />
          <p>
            <span className="font-semibold">Simulated demo result.</span> No network connection was attempted; this
            outcome comes from the built-in mock adapter.
          </p>
        </div>
      ) : (
        <div className="flex items-start gap-2.5 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs leading-5 text-slate-700">
          <DatabaseZap className="mt-0.5 size-3.5 shrink-0 text-slate-500" aria-hidden="true" />
          <p>
            <span className="font-semibold">Live result.</span> The backend opened a short-lived PostgreSQL
            connection directly to the registered instance.
          </p>
        </div>
      )}

      <dl className="divide-y divide-border/70 overflow-hidden rounded-lg border border-slate-200">
        <DetailRow label="Status">{result.success ? "Success" : "Failed"}</DetailRow>
        <DetailRow label="Connection latency">
          <span className="tabular-nums">{result.latencyMs} ms</span>
        </DetailRow>
        <DetailRow label="PostgreSQL version">
          <span className="break-words">{result.serverVersion ?? "Not available"}</span>
        </DetailRow>
        <DetailRow label="Data source">
          {simulated ? (
            <MockBadge label="Simulated" />
          ) : (
            <Badge variant="neutral">Live</Badge>
          )}
        </DetailRow>
        {result.errorCode ? (
          <DetailRow label="Error code">
            <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">
              {result.errorCode}
            </code>
          </DetailRow>
        ) : null}
        <DetailRow label="Tested at">{formatDateTime(result.testedAt)}</DetailRow>
      </dl>

      {result.errorMessage ? (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-3">
          <p className="text-xs font-semibold tracking-wide text-red-900 uppercase">Error explanation</p>
          <p className="mt-1 text-sm leading-6 text-red-800">{result.errorMessage}</p>
        </div>
      ) : null}
    </div>
  );
}

export function TestConnectionDialog({ state, onClose }: TestConnectionDialogProps) {
  const profile = state?.profile ?? null;

  return (
    <Dialog open={state !== null} onOpenChange={(next) => (next ? undefined : onClose())}>
      <DialogContent className="max-w-xl" closeLabel="Close connection test result">
        <DialogHeader>
          <DialogTitle>Test connection</DialogTitle>
          <DialogDescription>
            {profile
              ? `${profile.name} · ${profile.host}:${profile.port}/${profile.databaseName}`
              : "Connection test result"}
          </DialogDescription>
        </DialogHeader>

        {state?.status === "running" ? (
          <div role="status" className="flex flex-col items-center justify-center gap-3 px-4 py-8 text-center">
            <Loader2 className="size-7 animate-spin text-primary" aria-hidden="true" />
            <p className="text-sm font-medium text-slate-900">Testing connection…</p>
            <p className="max-w-sm text-xs leading-5 text-muted-foreground">
              {profile?.isDemo
                ? "Resolving the simulated demo outcome from the mock adapter. No network connection is attempted."
                : "The backend is opening a short-lived PostgreSQL connection with the configured timeout and TLS mode."}
            </p>
          </div>
        ) : null}

        {state?.status === "error" ? (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-3">
            <p className="text-sm font-semibold text-red-900">Connection test could not be completed</p>
            <p className="mt-1 text-sm leading-6 text-red-800">{state.message}</p>
          </div>
        ) : null}

        {state?.status === "result" ? <ResultBody profile={state.profile} result={state.result} /> : null}

        <DialogFooter className="border-t border-border/70 pt-4">
          {state?.status === "running" ? (
            <p className="flex items-center gap-1.5 text-xs text-muted-foreground sm:mr-auto">
              <Clock className="size-3.5" aria-hidden="true" />
              Connection attempts time out after the backend-configured limit.
            </p>
          ) : null}
          <Button type="button" variant="outline" onClick={onClose}>
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
