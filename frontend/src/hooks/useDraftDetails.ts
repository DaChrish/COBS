import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { Draft, DraftPhotoStatus, Match } from "../api/types";
import i18n from "../i18n";
import { describeFailure } from "../utils/errors";
import { notifyError } from "../utils/notify";
import type { WSEvent } from "./useWebSocket";

/**
 * Photo status and matches per draft for the admin drafts tab.
 *
 * Details are loaded once per draft id; a refetched draft list with the same
 * ids loads nothing. Live events reload only the draft they concern. A failed
 * reload keeps the last data and is reported once until a reload succeeds.
 * With `photos: false` (casual tournaments) no photo status is loaded.
 */
export function useDraftDetails(
  tournamentId: string,
  drafts: Draft[] | null,
  refetchDrafts: () => unknown,
  { photos = true }: { photos?: boolean } = {},
): {
  photoStatus: Record<string, DraftPhotoStatus>;
  matchesByDraft: Record<string, Match[]>;
  reloadDraft(draftId: string): Promise<void>;
  reloadAllDrafts(): Promise<void>;
  /** Drops a deleted draft's details; returns the draft that is active again, if known. */
  forgetDraft(draftId: string): string | null;
  handleEvent(event: WSEvent): void;
} {
  const [photoStatus, setPhotoStatus] = useState<Record<string, DraftPhotoStatus>>({});
  const [matchesByDraft, setMatchesByDraft] = useState<Record<string, Match[]>>({});

  // Latest reload per draft; answers of an older reload are dropped.
  const latestReload = useRef<Record<string, number>>({});
  // Drafts whose last reload failed. Notify only when the first one fails.
  const failing = useRef(new Set<string>());
  const requested = useRef({ tournamentId, ids: new Set<string>() });
  const draftsRef = useRef(drafts);
  draftsRef.current = drafts;

  const reloadDraft = useCallback(async (draftId: string) => {
    const reload = (latestReload.current[draftId] ?? 0) + 1;
    latestReload.current[draftId] = reload;
    const base = `/tournaments/${tournamentId}/drafts/${draftId}`;
    const [status, matches] = await Promise.allSettled([
      photos ? apiFetch<DraftPhotoStatus>(`${base}/photos/status`) : Promise.resolve(null),
      apiFetch<Match[]>(`${base}/matches`),
    ]);
    if (latestReload.current[draftId] !== reload) return;

    if (status.status === "fulfilled" && status.value !== null) {
      const value = status.value;
      setPhotoStatus((prev) => ({ ...prev, [draftId]: value }));
    }
    if (matches.status === "fulfilled") {
      setMatchesByDraft((prev) => ({ ...prev, [draftId]: matches.value }));
    }
    const failure = [status, matches].find((r) => r.status === "rejected");
    if (!failure) {
      failing.current.delete(draftId);
      return;
    }
    const alreadyReported = failing.current.size > 0;
    failing.current.add(draftId);
    if (!alreadyReported) {
      notifyError(describeFailure(failure.reason, i18n.t("adminTournament.draftDetailsLoadFailed"), i18n.t));
    }
  }, [tournamentId, photos]);

  const reloadAllDrafts = useCallback(async () => {
    await Promise.all((draftsRef.current ?? []).map((d) => reloadDraft(d.id)));
  }, [reloadDraft]);

  const forgetDraft = useCallback((draftId: string) => {
    // A reload still on its way must not bring the deleted draft back.
    latestReload.current[draftId] = (latestReload.current[draftId] ?? 0) + 1;
    failing.current.delete(draftId);
    requested.current.ids.delete(draftId);
    const without = <T,>(prev: Record<string, T>) => {
      if (!(draftId in prev)) return prev;
      const next = { ...prev };
      delete next[draftId];
      return next;
    };
    setPhotoStatus(without);
    setMatchesByDraft(without);
    const remaining = (draftsRef.current ?? []).filter((d) => d.id !== draftId);
    if (remaining.length === 0) return null;
    return remaining.reduce((a, b) => (b.round_number > a.round_number ? b : a)).id;
  }, []);

  // Load details when the set of draft ids changes, not on every new array.
  const idsKey = drafts ? drafts.map((d) => d.id).join(",") : "";
  useEffect(() => {
    if (requested.current.tournamentId !== tournamentId) {
      requested.current = { tournamentId, ids: new Set() };
      setPhotoStatus({});
      setMatchesByDraft({});
    }
    for (const id of idsKey ? idsKey.split(",") : []) {
      if (requested.current.ids.has(id)) continue;
      requested.current.ids.add(id);
      void reloadDraft(id);
    }
  }, [idsKey, tournamentId, reloadDraft]);

  const handleEvent = useCallback((event: WSEvent) => {
    const draftId = typeof event.data?.draft_id === "string" ? event.data.draft_id : null;
    const known = draftId !== null && (draftsRef.current ?? []).some((d) => d.id === draftId);
    switch (event.event) {
      case "match_reported":
        if (known) void reloadDraft(draftId);
        else refetchDrafts();
        break;
      case "pairings_ready":
        // The pod timer is cleared with new pairings, so the list changes too.
        if (known) void reloadDraft(draftId);
        refetchDrafts();
        break;
      case "round_reset":
      case "pod_changed":
        if (known) void reloadDraft(draftId);
        refetchDrafts();
        break;
      case "draft_reset": {
        const reactivated = draftId !== null ? forgetDraft(draftId) : null;
        refetchDrafts();
        if (reactivated) void reloadDraft(reactivated);
        break;
      }
      case "timer_update":
      case "draft_created":
      case "status_changed":
        refetchDrafts();
        break;
      case "reconnected":
        refetchDrafts();
        void reloadAllDrafts();
        break;
    }
  }, [reloadDraft, reloadAllDrafts, refetchDrafts, forgetDraft]);

  return { photoStatus, matchesByDraft, reloadDraft, reloadAllDrafts, forgetDraft, handleEvent };
}
