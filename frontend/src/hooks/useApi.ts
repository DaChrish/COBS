import { useState, useEffect, useCallback, useRef } from "react";
import { apiFetch } from "../api/client";
import i18n from "../i18n";
import { describeError } from "../utils/errors";

interface ApiState<T> {
  /** The path the data and error belong to. */
  path: string | null;
  data: T | null;
  error: string | null;
  /** The raw rejection behind `error` (e.g. an ApiError with its status). */
  failure: unknown;
  /** A response (success or failure) has arrived for `path`. */
  settled: boolean;
}

/**
 * Loads `path` and keeps the result. `loading` is true only until the first
 * response for the current path; a refetch keeps the old data on screen
 * instead of flashing a loader. Only the most recently started request may
 * update the state, so late answers (an old path, an earlier refetch) are
 * dropped.
 *
 * `refetch()` resolves once its result is in place: to the error text (from
 * `describeError`, in the language at that moment) if it failed, otherwise
 * (or when a newer request took over) to null. It never
 * rejects, so callers can await it to keep an action locked until the
 * refreshed data is on screen.
 */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<ApiState<T>>({
    path, data: null, error: null, failure: null, settled: false,
  });
  const latestRequest = useRef(0);
  const currentPath = useRef(path);
  currentPath.current = path;

  const fetchData = useCallback(async (): Promise<string | null> => {
    // A refetch captured before the path changed must not compete with the
    // request for the new path.
    if (currentPath.current !== path) return null;
    const request = ++latestRequest.current;
    if (!path) {
      setState({ path, data: null, error: null, failure: null, settled: true });
      return null;
    }
    try {
      const result = await apiFetch<T>(path);
      if (request !== latestRequest.current) return null;
      setState({ path, data: result, error: null, failure: null, settled: true });
      return null;
    } catch (e) {
      if (request !== latestRequest.current) return null;
      const message = describeError(e, i18n.t);
      setState((prev) => ({
        path,
        data: prev.path === path ? prev.data : null,
        error: message,
        failure: e,
        settled: true,
      }));
      return message;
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
    failure: current ? state.failure : null,
    loading: path !== null && !(current && state.settled),
    refetch: fetchData,
  };
}
