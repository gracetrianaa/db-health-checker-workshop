import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Database,
  RefreshCw,
  Server,
  ShieldAlert,
  ShieldCheck,
  TriangleAlert,
} from "lucide-react";

import { useHealthQuery, useOverviewQuery } from "@/api/queries";
import type { AttentionItem, RecentCheckItem } from "@/api/types";
import { EmptyState } from "@/components/EmptyState";
import { MockBadge } from "@/components/MockBadge";
import { StatusBadge } from "@/components/status/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { getAppEnvironment } from "@/lib/env";
import { formatDateTime, formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

const KPI_TONES = {
  blue: "bg-blue-50 text-blue-700",
  emerald: "bg-emerald-50 text-emerald-700",
  amber: "bg-amber-50 text-amber-700",
  red: "bg-red-50 text-red-700",
} as const;

const STATUS_DOT_TONES = {
  success: "bg-emerald-500",
  warning: "bg-amber-500",
  critical: "bg-red-500",
  neutral: "bg-slate-300",
  info: "bg-sky-500",
} as const;

type StatusTone = keyof typeof STATUS_DOT_TONES;

interface StatusRowProps {
  label: string;
  value: string;
  detail?: string;
  tone: StatusTone;
  pulse?: boolean;
}

function StatusRow({ label, value, detail, tone, pulse = false }: StatusRowProps) {
  return (
    <div className="flex items-start justify-between gap-4 px-5 py-3.5 sm:px-6">
      <div className="min-w-0">
        <dt className="text-sm font-medium text-slate-700">{label}</dt>
        {detail ? <p className="mt-0.5 text-xs leading-5 text-muted-foreground">{detail}</p> : null}
      </div>
      <dd className="flex shrink-0 items-center gap-2 text-sm font-medium text-slate-800">
        <span className={cn("size-2 rounded-full", STATUS_DOT_TONES[tone], pulse && "animate-pulse")} aria-hidden="true" />
        {value}
      </dd>
    </div>
  );
}

function AttentionList({ items }: { items: AttentionItem[] }) {
  return (
    <ul className="divide-y divide-border/70 border-t border-border/70">
      {items.map((item) => (
        <li key={item.id} className="flex items-center justify-between gap-4 px-5 py-3.5 sm:px-6">
          <div className="min-w-0">
            <p className="truncate text-sm font-medium text-slate-900">{item.name}</p>
            <p className="mt-0.5 truncate text-xs text-muted-foreground">
              <span className="capitalize">{item.environment}</span> &middot; {item.scenarioKey ?? "live target"}{" "}
              &middot; {formatDateTime(item.lastCheckedAt)}
            </p>
          </div>
          <StatusBadge status={item.lastStatus} />
        </li>
      ))}
    </ul>
  );
}

function RecentChecksList({ items }: { items: RecentCheckItem[] }) {
  return (
    <ul className="divide-y divide-border/70 border-t border-border/70">
      {items.map((item) => (
        <li key={item.id} className="flex items-center justify-between gap-4 px-5 py-3.5 sm:px-6">
          <div className="min-w-0">
            <p className="truncate text-sm font-medium text-slate-900">{item.databaseName}</p>
            <p className="mt-0.5 truncate text-xs text-muted-foreground">
              <span className="capitalize">{item.triggerType}</span> &middot;{" "}
              {formatDateTime(item.finishedAt ?? item.startedAt)}
              {item.durationMs !== null ? ` \u00b7 ${formatNumber(item.durationMs)} ms` : ""}
            </p>
          </div>
          {item.overallStatus ? (
            <StatusBadge status={item.overallStatus} />
          ) : (
            <span className="text-xs font-medium text-muted-foreground">{item.executionStatus}</span>
          )}
        </li>
      ))}
    </ul>
  );
}

export function OverviewPage() {
  const overviewQuery = useOverviewQuery();
  const healthQuery = useHealthQuery();
  const environment = getAppEnvironment();
  const demoMode = healthQuery.data?.mockMode ?? overviewQuery.data?.mockMode ?? false;

  const summary = overviewQuery.data?.summary;
  const isInitialLoading = overviewQuery.isPending;
  const isRefreshing = overviewQuery.isFetching || healthQuery.isFetching;

  const stats = [
    {
      label: "Monitored databases",
      value: summary?.totalDatabases,
      icon: Database,
      tone: KPI_TONES.blue,
      hint: summary
        ? `${formatNumber(summary.enabledDatabases)} enabled \u00b7 ${formatNumber(summary.pausedDatabases)} paused`
        : "Awaiting inventory data",
    },
    {
      label: "Healthy",
      value: summary?.healthy,
      icon: CheckCircle2,
      tone: KPI_TONES.emerald,
      hint: "Latest check within thresholds",
    },
    {
      label: "Needs attention",
      value: summary ? summary.warning + summary.critical : undefined,
      icon: TriangleAlert,
      tone: KPI_TONES.amber,
      hint: summary
        ? `${formatNumber(summary.warning)} warning \u00b7 ${formatNumber(summary.critical)} critical`
        : "Warning and critical targets",
    },
    {
      label: "Critical",
      value: summary?.critical,
      icon: ShieldAlert,
      tone: KPI_TONES.red,
      hint: "Immediate review required",
    },
  ];

  const health = healthQuery.data;
  const apiRow: Pick<StatusRowProps, "tone" | "value" | "detail" | "pulse"> = healthQuery.isPending
    ? { tone: "neutral", value: "Checking", pulse: true }
    : healthQuery.isError
      ? {
          tone: "critical",
          value: "Unreachable",
          detail: healthQuery.error instanceof Error ? healthQuery.error.message : "No response from the API",
        }
      : {
          tone: health?.status === "ok" ? "success" : "warning",
          value: health?.status === "ok" ? "Operational" : "Degraded",
          detail: `${health?.service ?? "DB Sentinel API"} \u00b7 v${health?.version ?? "unknown"}`,
        };

  const databaseRow: Pick<StatusRowProps, "tone" | "value" | "detail" | "pulse"> = healthQuery.isPending
    ? { tone: "neutral", value: "Checking", pulse: true }
    : healthQuery.isError
      ? { tone: "neutral", value: "Unknown", detail: "Requires a reachable API" }
      : health?.database.status === "connected"
        ? { tone: "success", value: "Connected", detail: "PostgreSQL application store" }
        : { tone: "critical", value: "Disconnected", detail: "PostgreSQL application store" };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <p className="max-w-2xl text-sm leading-6 text-muted-foreground">
          A consolidated view of PostgreSQL health, check activity, and platform connectivity across your registered
          estate.
        </p>
        <p className="shrink-0 text-xs text-muted-foreground">
          Snapshot generated{" "}
          <span className="font-medium text-slate-600">
            {overviewQuery.data ? formatDateTime(overviewQuery.data.generatedAt) : "Not yet"}
          </span>
        </p>
      </div>

      {overviewQuery.isError ? (
        <Card className="border-red-200 bg-red-50/60">
          <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5">
            <div className="flex items-start gap-3">
              <AlertTriangle className="mt-0.5 size-5 shrink-0 text-red-600" aria-hidden="true" />
              <div>
                <p className="text-sm font-semibold text-red-900">Overview data is unavailable</p>
                <p className="mt-0.5 text-sm text-red-800/80">
                  {overviewQuery.error instanceof Error
                    ? overviewQuery.error.message
                    : "The overview request failed."}
                </p>
              </div>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="border-red-200 bg-white text-red-800 hover:bg-red-50 hover:text-red-900"
              onClick={() => void overviewQuery.refetch()}
              disabled={overviewQuery.isFetching}
            >
              <RefreshCw className={cn("size-3.5", overviewQuery.isFetching && "animate-spin")} />
              Retry
            </Button>
          </CardContent>
        </Card>
      ) : null}

      <section aria-label="Estate summary" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {stats.map((stat) => {
          const Icon = stat.icon;
          return (
            <Card key={stat.label}>
              <CardContent className="p-5">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-[11px] font-semibold tracking-[0.08em] text-muted-foreground uppercase">
                      {stat.label}
                    </p>
                    {isInitialLoading ? (
                      <Skeleton className="mt-2.5 h-9 w-16" />
                    ) : (
                      <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-900 tabular-nums">
                        {stat.value === undefined ? "\u2014" : formatNumber(stat.value)}
                      </p>
                    )}
                  </div>
                  <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", stat.tone)}>
                    <Icon className="size-[18px]" aria-hidden="true" />
                  </span>
                </div>
                <p className="mt-3 text-xs text-muted-foreground">{stat.hint}</p>
              </CardContent>
            </Card>
          );
        })}
      </section>

      <section className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader>
            <div>
              <CardTitle>Databases requiring attention</CardTitle>
              <CardDescription>
                {demoMode
                  ? "Warning and critical simulated targets, ordered by severity."
                  : "Warning and critical targets from the latest completed checks, ordered by severity."}
              </CardDescription>
            </div>
            {demoMode ? <MockBadge /> : null}
          </CardHeader>
          <CardContent className="px-0 pb-0 sm:px-0 sm:pb-0">
            {overviewQuery.data && overviewQuery.data.attention.length > 0 ? (
              <AttentionList items={overviewQuery.data.attention} />
            ) : (
              <EmptyState
                icon={ShieldCheck}
                tone="positive"
                title="No databases to review yet"
                description={
                  demoMode
                    ? "There are no simulated profiles in the estate. Warning and critical targets will appear here once databases have been registered and checked."
                    : "No warning or critical targets have been reported. Targets will appear here once databases have been registered and health checks run."
                }
              />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Platform status</CardTitle>
              <CardDescription>Live connectivity to Sentinel&rsquo;s own services.</CardDescription>
            </div>
            <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-600">
              <Server className="size-4" aria-hidden="true" />
            </span>
          </CardHeader>
          <CardContent className="px-0 pb-0 sm:px-0 sm:pb-0">
            <dl className="divide-y divide-border/70 border-t border-border/70">
              <StatusRow label="API service" {...apiRow} />
              <StatusRow label="Application database" {...databaseRow} />
              <StatusRow
                label="Monitored data source"
                value={demoMode ? "Simulated" : "Live"}
                detail={
                  demoMode
                    ? "Mock adapter \u00b7 no external connections"
                    : "Registered PostgreSQL targets \u00b7 connections on demand"
                }
                tone={demoMode ? "warning" : "success"}
              />
              <StatusRow label="Environment" value={environment.label} detail="Deployment indicator" tone="info" />
            </dl>
          </CardContent>
          <CardFooter className="justify-between gap-3">
            <p className="text-xs text-muted-foreground">
              Checked{" "}
              <span className="font-medium text-slate-600">
                {health ? formatDateTime(health.timestamp) : "Not yet"}
              </span>
            </p>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                void overviewQuery.refetch();
                void healthQuery.refetch();
              }}
              disabled={isRefreshing}
            >
              <RefreshCw className={cn("size-3.5", isRefreshing && "animate-spin")} />
              Refresh
            </Button>
          </CardFooter>
        </Card>
      </section>

      <Card>
        <CardHeader>
          <div>
            <CardTitle>Recent health checks</CardTitle>
            <CardDescription>
              {demoMode
                ? "The latest simulated check runs across all registered databases."
                : "The latest check runs across all registered databases."}
            </CardDescription>
          </div>
          {demoMode ? <MockBadge /> : null}
        </CardHeader>
        <CardContent className="px-0 pb-0 sm:px-0 sm:pb-0">
          {overviewQuery.data && overviewQuery.data.recentChecks.length > 0 ? (
            <RecentChecksList items={overviewQuery.data.recentChecks} />
          ) : (
            <EmptyState
              icon={Activity}
              title="No health checks recorded"
              description={
                demoMode
                  ? "Scheduled and manual simulated checks will appear here once monitoring profiles are active."
                  : "Scheduled and manual health-check runs will appear here once monitoring profiles are active."
              }
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
