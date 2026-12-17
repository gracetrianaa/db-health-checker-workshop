import { useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Database,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  SearchX,
  Trash2,
  X,
  Zap,
} from "lucide-react";

import { api, ApiError } from "@/api/client";
import { invalidateInventory, useDatabasesQuery } from "@/api/queries";
import type { ConnectionStatus, DatabaseEnvironment, DatabaseProfile } from "@/api/types";
import { EmptyState } from "@/components/EmptyState";
import { MockBadge } from "@/components/MockBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { DatabaseFormDialog } from "@/features/inventory/DatabaseFormDialog";
import { DeleteDatabaseDialog } from "@/features/inventory/DeleteDatabaseDialog";
import {
  CONNECTION_STATUS_BADGE_STYLES,
  CONNECTION_STATUS_LABELS,
  CONNECTION_STATUS_OPTIONS,
  ENVIRONMENT_BADGE_STYLES,
  ENVIRONMENT_LABELS,
  ENVIRONMENT_OPTIONS,
} from "@/features/inventory/labels";
import { TestConnectionDialog, type TestDialogState } from "@/features/inventory/TestConnectionDialog";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useQueryClient } from "@tanstack/react-query";

function EnvironmentBadge({ environment }: { environment: DatabaseEnvironment }) {
  return (
    <span
      className={cn(
        "inline-flex w-fit items-center rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        ENVIRONMENT_BADGE_STYLES[environment],
      )}
    >
      {ENVIRONMENT_LABELS[environment]}
    </span>
  );
}

function ConnectionStatusCell({ profile }: { profile: DatabaseProfile }) {
  const style = CONNECTION_STATUS_BADGE_STYLES[profile.connectionStatus];
  return (
    <div className="space-y-1">
      <span
        className={cn(
          "inline-flex w-fit items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap",
          style.badge,
        )}
      >
        <span className={cn("size-1.5 rounded-full", style.dot)} aria-hidden="true" />
        {CONNECTION_STATUS_LABELS[profile.connectionStatus]}
      </span>
      <p className="text-[11px] text-muted-foreground">{profile.isDemo ? "Simulated" : "Live check"}</p>
    </div>
  );
}

function InventoryTableSkeleton() {
  return (
    <div role="status" aria-live="polite">
      <span className="sr-only">Loading database profiles…</span>
      <div className="divide-y divide-border/60">
        {[0, 1, 2].map((row) => (
          <div key={row} className="flex items-center gap-6 px-5 py-4 sm:px-6">
            <div className="min-w-0 flex-1 space-y-2">
              <Skeleton className="h-4 w-40" />
              <Skeleton className="h-3 w-28" />
            </div>
            <Skeleton className="hidden h-5 w-24 sm:block" />
            <Skeleton className="hidden h-4 w-32 md:block" />
            <Skeleton className="hidden h-5 w-24 lg:block" />
            <Skeleton className="h-8 w-44" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function InventoryPage() {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [environment, setEnvironment] = useState<DatabaseEnvironment | "">("");
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus | "">("");
  const [formOpen, setFormOpen] = useState(false);
  const [editingProfile, setEditingProfile] = useState<DatabaseProfile | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<DatabaseProfile | null>(null);
  const [testState, setTestState] = useState<TestDialogState | null>(null);
  const testRequestRef = useRef(0);

  const filters = useMemo(
    () => ({ search, environment, connectionStatus }),
    [search, environment, connectionStatus],
  );
  const databasesQuery = useDatabasesQuery(filters);
  const listing = databasesQuery.data;
  const items = listing?.items ?? [];
  const demoMode = listing?.demoMode ?? false;
  const hasFilters = Boolean(search.trim() || environment || connectionStatus);
  const testingId = testState?.status === "running" ? testState.profile.id : null;

  function clearFilters() {
    setSearch("");
    setEnvironment("");
    setConnectionStatus("");
  }

  function openCreateDialog() {
    setEditingProfile(null);
    setFormOpen(true);
  }

  function openEditDialog(profile: DatabaseProfile) {
    setEditingProfile(profile);
    setFormOpen(true);
  }

  async function handleTestConnection(profile: DatabaseProfile) {
    const requestId = ++testRequestRef.current;
    setTestState({ profile, status: "running" });
    try {
      const result = await api.testDatabaseConnection(profile.id);
      if (requestId !== testRequestRef.current) {
        return;
      }
      setTestState({ profile, status: "result", result });
      void invalidateInventory(queryClient);
    } catch (error) {
      if (requestId !== testRequestRef.current) {
        return;
      }
      setTestState({
        profile,
        status: "error",
        message:
          error instanceof ApiError
            ? error.message
            : "The connection test could not be completed. Try again.",
      });
    }
  }

  function closeTestDialog() {
    testRequestRef.current += 1;
    setTestState(null);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <p className="max-w-3xl text-sm leading-6 text-muted-foreground">
          Register and manage PostgreSQL instances across Production, UAT, and Development. Live connection tests run
          only when you press Test Connection; demo profiles are fictional and are never contacted over the network.
        </p>
        <Button type="button" onClick={openCreateDialog} className="w-fit">
          <Plus className="size-4" aria-hidden="true" />
          Add database
        </Button>
      </div>

      <Card>
        <div className="flex flex-col gap-3 border-b border-border/70 p-4 sm:p-5">
          <div className="flex flex-col gap-2 lg:flex-row lg:items-center">
            <div className="relative min-w-0 flex-1">
              <Search
                className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                type="search"
                aria-label="Search databases"
                placeholder="Search by database name, host, database, or owner team"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                className="pl-9"
              />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Select
                aria-label="Filter by environment"
                value={environment}
                onChange={(event) => setEnvironment(event.target.value as DatabaseEnvironment | "")}
                className="w-[168px]"
              >
                <option value="">All environments</option>
                {ENVIRONMENT_OPTIONS.map((value) => (
                  <option key={value} value={value}>
                    {ENVIRONMENT_LABELS[value]}
                  </option>
                ))}
              </Select>
              <Select
                aria-label="Filter by connection status"
                value={connectionStatus}
                onChange={(event) => setConnectionStatus(event.target.value as ConnectionStatus | "")}
                className="w-[176px]"
              >
                <option value="">All connection statuses</option>
                {CONNECTION_STATUS_OPTIONS.map((value) => (
                  <option key={value} value={value}>
                    {CONNECTION_STATUS_LABELS[value]}
                  </option>
                ))}
              </Select>
              {hasFilters ? (
                <Button type="button" variant="ghost" size="sm" onClick={clearFilters}>
                  <X className="size-3.5" aria-hidden="true" />
                  Clear
                </Button>
              ) : null}
            </div>
          </div>

          {demoMode ? (
            <p className="flex items-start gap-2 text-xs leading-5 text-amber-900">
              <MockBadge label="Demo mode" />
              <span>
                Fictional mock profiles are labelled Mock and are read-only. Live profiles you register are stored
                normally and use real PostgreSQL connection tests.
              </span>
            </p>
          ) : null}
        </div>

        {databasesQuery.isError ? (
          <div className="flex flex-col gap-3 p-5 sm:flex-row sm:items-center sm:justify-between sm:p-6">
            <div className="flex items-start gap-3">
              <AlertTriangle className="mt-0.5 size-5 shrink-0 text-red-600" aria-hidden="true" />
              <div>
                <p role="alert" className="text-sm font-semibold text-red-900">
                  Database inventory is unavailable
                </p>
                <p className="mt-0.5 text-sm text-red-800/80">
                  {databasesQuery.error instanceof Error
                    ? databasesQuery.error.message
                    : "The database inventory request failed."}
                </p>
              </div>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="w-fit border-red-200 bg-white text-red-800 hover:bg-red-50 hover:text-red-900"
              onClick={() => void databasesQuery.refetch()}
              disabled={databasesQuery.isFetching}
            >
              <RefreshCw
                className={cn("size-3.5", databasesQuery.isFetching && "animate-spin")}
                aria-hidden="true"
              />
              Retry
            </Button>
          </div>
        ) : null}

        {!databasesQuery.isError && databasesQuery.isPending ? <InventoryTableSkeleton /> : null}

        {!databasesQuery.isError && listing && items.length === 0 ? (
          hasFilters ? (
            <EmptyState
              icon={SearchX}
              title="No databases match your filters"
              description="Try a different search term, or clear the environment and connection status filters to see every registered profile."
            >
              <Button type="button" variant="outline" size="sm" onClick={clearFilters}>
                Clear filters
              </Button>
            </EmptyState>
          ) : (
            <EmptyState
              icon={Database}
              title="No database profiles yet"
              description="Register a PostgreSQL instance to start building your inventory. Profiles store connection metadata securely and can be tested or edited at any time."
            >
              <Button type="button" size="sm" onClick={openCreateDialog}>
                <Plus className="size-4" aria-hidden="true" />
                Add database
              </Button>
            </EmptyState>
          )
        ) : null}

        {!databasesQuery.isError && listing && items.length > 0 ? (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[1120px] border-collapse text-left text-sm">
                <caption className="sr-only">Registered PostgreSQL database profiles</caption>
                <thead className="border-b border-border/70 bg-slate-50/70 text-[11px] tracking-[0.08em] text-muted-foreground uppercase">
                  <tr>
                    <th scope="col" className="px-4 py-3 font-semibold sm:pl-6">
                      Database name
                    </th>
                    <th scope="col" className="px-3 py-3 font-semibold">
                      Environment
                    </th>
                    <th scope="col" className="px-3 py-3 font-semibold">
                      Hostname
                    </th>
                    <th scope="col" className="px-3 py-3 font-semibold">
                      Port
                    </th>
                    <th scope="col" className="px-3 py-3 font-semibold">
                      Database type
                    </th>
                    <th scope="col" className="px-3 py-3 font-semibold">
                      Connection status
                    </th>
                    <th scope="col" className="px-3 py-3 font-semibold">
                      Monitoring status
                    </th>
                    <th scope="col" className="px-3 py-3 font-semibold">
                      Last checked
                    </th>
                    <th scope="col" className="px-4 py-3 text-right font-semibold sm:pr-6">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {items.map((profile) => {
                    const isTestingRow = testingId === profile.id;
                    const readOnlyHint = profile.isReadOnly ? "Demo profiles are read-only" : undefined;
                    return (
                      <tr key={profile.id} className="align-top transition-colors hover:bg-slate-50/60">
                        <td className="px-4 py-3.5 sm:pl-6">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-medium text-slate-900">{profile.name}</span>
                            {profile.isDemo ? <MockBadge /> : null}
                          </div>
                          <p className="mt-0.5 font-mono text-[11px] text-muted-foreground">
                            {profile.databaseName} &middot; {profile.username}
                          </p>
                          {profile.ownerTeam ? (
                            <p className="mt-0.5 text-[11px] text-muted-foreground">{profile.ownerTeam}</p>
                          ) : null}
                        </td>
                        <td className="px-3 py-3.5">
                          <EnvironmentBadge environment={profile.environment} />
                        </td>
                        <td className="px-3 py-3.5">
                          <span className="font-mono text-xs text-slate-700">{profile.host}</span>
                        </td>
                        <td className="px-3 py-3.5">
                          <span className="font-mono text-xs tabular-nums text-slate-700">{profile.port}</span>
                        </td>
                        <td className="px-3 py-3.5">
                          <span className="text-xs font-medium text-slate-700">PostgreSQL</span>
                          <p className="mt-0.5 text-[11px] text-muted-foreground">TLS: {profile.tlsMode}</p>
                        </td>
                        <td className="px-3 py-3.5">
                          <ConnectionStatusCell profile={profile} />
                        </td>
                        <td className="px-3 py-3.5">
                          {profile.isEnabled ? (
                            <Badge variant="success">Enabled</Badge>
                          ) : (
                            <Badge variant="neutral">Disabled</Badge>
                          )}
                        </td>
                        <td className="px-3 py-3.5">
                          {profile.lastConnectionCheckedAt ? (
                            <>
                              <span className="text-xs text-slate-700">
                                {formatDateTime(profile.lastConnectionCheckedAt)}
                              </span>
                              <p className="mt-0.5 text-[11px] text-muted-foreground">
                                {profile.lastConnectionLatencyMs !== null
                                  ? `${profile.lastConnectionLatencyMs} ms`
                                  : "Latency unknown"}
                                {profile.lastConnectionErrorCode ? ` \u00b7 ${profile.lastConnectionErrorCode}` : ""}
                              </p>
                            </>
                          ) : (
                            <span className="text-xs text-muted-foreground">Never</span>
                          )}
                        </td>
                        <td className="px-4 py-3.5 sm:pr-6">
                          <div className="flex justify-end gap-1.5">
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              onClick={() => void handleTestConnection(profile)}
                              disabled={testingId !== null}
                              aria-label={`Test connection for ${profile.name}`}
                            >
                              {isTestingRow ? (
                                <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                              ) : (
                                <Zap className="size-3.5" aria-hidden="true" />
                              )}
                              Test
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              onClick={() => openEditDialog(profile)}
                              disabled={profile.isReadOnly}
                              title={readOnlyHint}
                              aria-label={`Edit ${profile.name}`}
                            >
                              <Pencil className="size-3.5" aria-hidden="true" />
                              Edit
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="border-red-200 text-red-700 hover:bg-red-50 hover:text-red-800"
                              onClick={() => setDeleteTarget(profile)}
                              disabled={profile.isReadOnly}
                              title={readOnlyHint}
                              aria-label={`Delete ${profile.name}`}
                            >
                              <Trash2 className="size-3.5" aria-hidden="true" />
                              Delete
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="flex flex-col gap-1 border-t border-border/70 px-4 py-3 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between sm:px-6">
              <span>
                Showing {items.length} of {listing?.total ?? items.length} database profile
                {(listing?.total ?? items.length) === 1 ? "" : "s"}
              </span>
              <span>Last refreshed {listing ? formatDateTime(listing.generatedAt) : "Not yet"}</span>
            </div>
          </>
        ) : null}
      </Card>

      <DatabaseFormDialog
        open={formOpen}
        onOpenChange={setFormOpen}
        profile={editingProfile}
        onSaved={() => setFormOpen(false)}
      />

      <DeleteDatabaseDialog
        profile={deleteTarget}
        onOpenChange={(open) => {
          if (!open) {
            setDeleteTarget(null);
          }
        }}
        onDeleted={() => setDeleteTarget(null)}
      />

      <TestConnectionDialog state={testState} onClose={closeTestDialog} />
    </div>
  );
}
