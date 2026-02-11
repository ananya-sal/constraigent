/* React Query hooks for dashboard API. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch, buildQueryString } from "./client";
import type {
  DashboardData,
  DashboardFilters,
  InsightOutput,
  OccurrenceListItem,
  SubtagDrilldown,
} from "../types";

export function useRollups(filters: DashboardFilters) {
  const qs = buildQueryString(filters as Record<string, string | undefined>);
  return useQuery<DashboardData>({
    queryKey: ["rollups", filters],
    queryFn: () => apiFetch(`/api/dashboard/rollups${qs}`),
  });
}

export function useDrilldown(tag: string, subtag: string) {
  return useQuery<SubtagDrilldown>({
    queryKey: ["drilldown", tag, subtag],
    queryFn: () =>
      apiFetch(`/api/dashboard/drilldown/${tag}/${subtag}`),
    enabled: !!tag && !!subtag,
  });
}

export function useInsights(tag: string, subtag: string) {
  return useQuery<InsightOutput>({
    queryKey: ["insights", tag, subtag],
    queryFn: () =>
      apiFetch(`/api/dashboard/insights/${tag}/${subtag}`),
    enabled: !!tag && !!subtag,
  });
}

export function useOccurrences(
  filters: DashboardFilters & { status?: string },
) {
  const qs = buildQueryString(
    filters as Record<string, string | undefined>,
  );
  return useQuery<OccurrenceListItem[]>({
    queryKey: ["occurrences", filters],
    queryFn: () => apiFetch(`/api/dashboard/occurrences${qs}`),
  });
}

export function usePublishOccurrence() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (occurrenceId: string) =>
      apiFetch<{ status: string; occurrence_id: string }>(
        `/api/dashboard/occurrences/${occurrenceId}/publish`,
        { method: "POST" },
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["occurrences"] });
    },
  });
}
