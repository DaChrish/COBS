import { useCallback, useRef, useState } from "react";
import type { Draft } from "../api/types";
import { useApi } from "./useApi";

/**
 * The drafts for the pod tables of a standings view, and the `refreshKey`
 * they reload on. Nothing loads while `enabled` is false (the pod view was
 * never chosen). `reload()` reloads the drafts and changes the key only once
 * they are in place, so a pod table never asks for a draft the fresh list no
 * longer has (e.g. after a reset). Of overlapping reloads only the latest
 * changes the key.
 */
export function usePodRefresh(tournamentId: string | undefined, enabled: boolean): {
  drafts: Draft[] | null;
  error: string | null;
  refreshKey: string;
  reload: () => Promise<void>;
} {
  const { data, error, refetch } = useApi<Draft[]>(
    enabled && tournamentId ? `/tournaments/${tournamentId}/drafts` : null
  );
  const [count, setCount] = useState(0);
  const latest = useRef(0);

  const reload = useCallback(async () => {
    if (!enabled) return;
    const reloadId = ++latest.current;
    await refetch();
    if (reloadId === latest.current) setCount((n) => n + 1);
  }, [enabled, refetch]);

  return { drafts: data, error, refreshKey: String(count), reload };
}
