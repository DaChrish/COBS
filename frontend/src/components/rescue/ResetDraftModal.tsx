import { useState } from "react";
import { Alert, Button, Group, Modal, Stack, Text } from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { ApiError, apiFetch } from "../../api/client";
import type { Draft, Match } from "../../api/types";
import { useIsMobile } from "../../hooks/useIsMobile";
import { describeFailure } from "../../utils/errors";
import { countReported } from "./counts";

interface Props {
  tournamentId: string;
  /** The draft that is deleted; null keeps the dialog closed. */
  draft: Draft | null;
  draftMatches: Match[];
  /** Photos of the draft as the tab knows them; with any, no reset is offered. */
  photoCount: number;
  onClose: () => void;
  /** Reload after the reset; the dialog closes once it is done. */
  onDone: () => Promise<unknown>;
}

/** The server refuses a draft with photos, with or without force. */
const PHOTOS_REFUSAL = /^Draft hat \d+ Fotos und kann nicht zurückgesetzt werden$/;

/** Asks before the latest draft is deleted with its pods and matches. */
export function ResetDraftModal({ tournamentId, draft, draftMatches, photoCount, onClose, onDone }: Props) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The server found photos the tab did not know of: confirming again cannot help.
  const [refused, setRefused] = useState(false);

  const reported = countReported(draftMatches);

  const close = () => {
    if (!sending) onClose();
  };

  // Sends force only for results the admin was shown; a 409 is shown, not retried.
  const confirm = async () => {
    if (!draft) return;
    setSending(true);
    setError(null);
    try {
      try {
        await apiFetch(`/tournaments/${tournamentId}/drafts/${draft.id}/reset`, {
          method: "POST",
          body: JSON.stringify({ force: reported > 0 }),
        });
      } catch (e) {
        setError(describeFailure(e, t("rescue.resetDraftFailed"), t));
        if (e instanceof ApiError && e.status === 409 && PHOTOS_REFUSAL.test(e.detail ?? "")) {
          setRefused(true);
        }
        return;
      }
      await onDone();
      onClose();
    } finally {
      setSending(false);
    }
  };

  return (
    <Modal opened={draft !== null} onClose={close} title={t("rescue.resetDraftTitle")}
      fullScreen={isMobile} centered>
      {draft && (
        <Stack gap="md">
          {photoCount > 0 ? (
            <Text>{t("rescue.resetDraftPhotos", { count: photoCount })}</Text>
          ) : (
            <>
              <Text>{t("rescue.resetDraftText", { round: draft.round_number })}</Text>
              <Text>{t("rescue.resetDraftSamePods")}</Text>
              {reported > 0 && (
                <Alert color="red" icon={<IconAlertCircle size={20} />}>
                  {t("rescue.resetRoundReported", { count: reported })}
                </Alert>
              )}
            </>
          )}
          {error && (
            <Alert color="red" icon={<IconAlertCircle size={20} />}>{error}</Alert>
          )}
          <Group justify="flex-end" gap="sm">
            <Button variant="default" disabled={sending} onClick={close}>
              {photoCount > 0 ? t("rescue.close") : t("common.cancel")}
            </Button>
            {photoCount === 0 && (
              <Button color="red" loading={sending} disabled={refused} onClick={confirm}>
                {t("rescue.reset")}
              </Button>
            )}
          </Group>
        </Stack>
      )}
    </Modal>
  );
}
