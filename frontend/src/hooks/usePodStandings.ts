import { useEffect, useRef } from "react";
import type { Match, PodStandings } from "../api/types";
import { useApi } from "./useApi";

/** Live events after which a pod table may have changed. */
export const STANDINGS_EVENTS = [
  "match_reported",
  "pairings_ready",
  "round_reset",
  "draft_reset",
  "pod_changed",
  "draft_created",
  "player_dropped",
  "status_changed",
  "reconnected",
];

/**
 * A key that changes exactly when the pod tables can change: a match result
 * that counts (reported, with its score) or a drop. A report of only one
 * player does not count yet and leaves the key alone.
 */
export function standingsRefreshKey(
  matches: Match[] | null | undefined,
  players: { id: string; dropped: boolean }[] | null | undefined,
): string {
  const results = [...(matches ?? [])]
    .sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0))
    .map((m) => `${m.id}:${m.reported ? 1 : 0}:${m.player1_wins}-${m.player2_wins}`)
    .join("|");
  const dropped = (players ?? [])
    .filter((p) => p.dropped)
    .map((p) => p.id)
    .sort()
    .join(",");
  return `${results}#${dropped}`;
}

/**
 * Pod tables of one draft. Reloads when `refreshKey` changes from one value
 * to another. `undefined` means the caller's data is not loaded yet: the step
 * from `undefined` to a value loads nothing, since the path already did.
 */
export function usePodStandings(
  tournamentId: string | undefined,
  draftId: string | null | undefined,
  refreshKey?: string,
): {
  pods: PodStandings[] | null;
  error: string | null;
  loading: boolean;
  refetch: () => Promise<string | null>;
} {
  const path = tournamentId && draftId ? `/tournaments/${tournamentId}/drafts/${draftId}/standings` : null;
  const { data, error, loading, refetch } = useApi<PodStandings[]>(path);

  const previous = useRef({ path, refreshKey });
  useEffect(() => {
    const before = previous.current;
    previous.current = { path, refreshKey };
    // A new path loads by itself; reloading it as well would ask twice.
    if (before.path !== path) return;
    if (before.refreshKey === undefined || refreshKey === undefined) return;
    if (before.refreshKey === refreshKey) return;
    void refetch();
  }, [path, refreshKey, refetch]);

  return { pods: data, error, loading, refetch };
}
