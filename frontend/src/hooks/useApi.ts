import { useState, useEffect, useCallback, useRef } from "react";
import { apiFetch } from "../api/client";

interface ApiState<T> {
  /** The path the data and error belong to. */
  path: string | null;
  data: T | null;
  error: string | null;
  /** A response (success or failure) has arrived for `path`. */
  settled: boolean;
}

/**
 * Loads `path` and keeps the result. `loading` is true only until the first
 * response for the current path; a refetch keeps the old data on screen
 * instead of flashing a loader. Only the most recently started request may
 * update the state, so late answers (an old path, an earlier refetch) are
 * dropped.
 */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<ApiState<T>>({
    path, data: null, error: null, settled: false,
  });
  const latestRequest = useRef(0);
  const currentPath = useRef(path);
  currentPath.current = path;

  const fetchData = useCallback(async () => {
    // A refetch captured before the path changed must not compete with the
    // request for the new path.
    if (currentPath.current !== path) return;
    const request = ++latestRequest.current;
    if (!path) {
      setState({ path, data: null, error: null, settled: true });
      return;
    }
    try {
      const result = await apiFetch<T>(path);
      if (request !== latestRequest.current) return;
      setState({ path, data: result, error: null, settled: true });
    } catch (e) {
      if (request !== latestRequest.current) return;
      const message = e instanceof Error ? e.message : "Unknown error";
      setState((prev) => ({
        path,
        data: prev.path === path ? prev.data : null,
        error: message,
        settled: true,
      }));
    }
  }, [path]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  // Until the state catches up with a new path, show nothing of the old one.
  const current = state.path === path;
  return {
    data: current ? state.data : null,
    error: current ? state.error : null,
    loading: path !== null && !(current && state.settled),
    refetch: fetchData,
  };
}
