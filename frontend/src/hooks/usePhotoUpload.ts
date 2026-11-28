import { useCallback, useRef, useState } from "react";
import { ApiError, apiFetch, apiUpload } from "../api/client";
import i18n from "../i18n";
import { notifyError } from "../utils/notify";

export type PhotoType = "POOL" | "DECK" | "RETURNED";

export interface UploadState {
  type: PhotoType;
  /** Files already sent successfully. */
  done: number;
  total: number;
}

/**
 * A readable text for a failed photo request. The server's text when it sent
 * one; otherwise (e.g. a proxy answering 413 without JSON, or no connection)
 * a fallback that names the action.
 */
export function describePhotoError(err: unknown, actionKey: string): string {
  const action = i18n.t(actionKey);
  if (err instanceof ApiError) {
    if (err.message && err.message !== `HTTP ${err.status}`) return err.message;
    if (err.status === 413) return i18n.t("draft.uploadTooLarge");
    return `${action} (HTTP ${err.status})`;
  }
  if (err instanceof TypeError) return `${action}: ${i18n.t("draft.noConnection")}`;
  return err instanceof Error && err.message ? `${action}: ${err.message}` : action;
}

export function usePhotoUpload(opts: {
  tournamentId: string;
  draftId: string | undefined;
  onChanged: () => Promise<void>;
}): {
  upload: UploadState | null;
  uploadFiles(files: File[], type: PhotoType): Promise<void>;
  deletePhoto(id: string): Promise<void>;
} {
  const { tournamentId, draftId, onChanged } = opts;
  const [upload, setUpload] = useState<UploadState | null>(null);
  // Guards against a second start before the disabled inputs re-render.
  const busy = useRef(false);

  const refresh = useCallback(async () => {
    try {
      await onChanged();
    } catch (err) {
      notifyError(describePhotoError(err, "draft.photosLoadFailed"));
    }
  }, [onChanged]);

  const uploadFiles = useCallback(async (files: File[], type: PhotoType) => {
    if (!draftId || files.length === 0 || busy.current) return;
    busy.current = true;
    const total = files.length;
    setUpload({ type, done: 0, total });
    try {
      for (let i = 0; i < total; i++) {
        const form = new FormData();
        form.append("file", files[i]);
        try {
          await apiUpload(`/tournaments/${tournamentId}/drafts/${draftId}/photos/${type}`, form);
        } catch (err) {
          let message = `${files[i].name}: ${describePhotoError(err, "draft.uploadFailed")}`;
          const skipped = files.slice(i + 1).map((f) => f.name);
          if (skipped.length > 0) {
            message += ` – ${i18n.t("draft.uploadSkipped", { names: skipped.join(", ") })}`;
          }
          notifyError(message);
          return;
        }
        // The last file keeps done at total - 1 until the state clears below.
        if (i < total - 1) setUpload({ type, done: i + 1, total });
      }
    } finally {
      await refresh();
      setUpload(null);
      busy.current = false;
    }
  }, [tournamentId, draftId, refresh]);

  const deletePhoto = useCallback(async (id: string) => {
    if (!draftId || busy.current) return;
    try {
      await apiFetch(`/tournaments/${tournamentId}/drafts/${draftId}/photos/item/${id}`, { method: "DELETE" });
    } catch (err) {
      notifyError(describePhotoError(err, "draft.deleteFailed"));
    }
    await refresh();
  }, [tournamentId, draftId, refresh]);

  return { upload, uploadFiles, deletePhoto };
}
