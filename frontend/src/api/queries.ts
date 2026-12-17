import { keepPreviousData, useQuery, type QueryClient } from "@tanstack/react-query";

import { api } from "@/api/client";
import type { DatabaseFilters } from "@/api/types";

const REFRESH_INTERVAL_MS = 30_000;

export const queryKeys = {
  health: ["system", "health"] as const,
  overview: ["overview"] as const,
  databases: ["databases"] as const,
  databaseList: (filters: DatabaseFilters) => ["databases", "list", filters] as const,
};

export function useHealthQuery() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: api.getHealth,
    refetchInterval: REFRESH_INTERVAL_MS,
  });
}

export function useOverviewQuery() {
  return useQuery({
    queryKey: queryKeys.overview,
    queryFn: api.getOverview,
    refetchInterval: REFRESH_INTERVAL_MS,
  });
}

export function useDatabasesQuery(filters: DatabaseFilters) {
  return useQuery({
    queryKey: queryKeys.databaseList(filters),
    queryFn: () => api.getDatabases(filters),
    placeholderData: keepPreviousData,
    refetchInterval: REFRESH_INTERVAL_MS,
  });
}

export function invalidateInventory(queryClient: QueryClient): Promise<unknown> {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: queryKeys.databases }),
    queryClient.invalidateQueries({ queryKey: queryKeys.overview }),
  ]);
}
