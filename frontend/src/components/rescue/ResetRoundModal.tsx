import { useEffect, useState } from "react";
import { Alert, Button, Group, Modal, Stack, Text } from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { apiFetch } from "../../api/client";
import type { Match, Pod } from "../../api/types";
import { useIsMobile } from "../../hooks/useIsMobile";
import { describeFailure } from "../../utils/errors";
import { countReported, lastRound } from "./counts";

interface Props {
  tournamentId: string;
  draftId: string;
  /** The pod whose last round is deleted; null keeps the dialog closed. */
  pod: Pod | null;
  podMatches: Match[];
  onClose: () => void;
  /** Reload after the reset; the dialog closes once it is done. */
  onDone: () => Promise<unknown>;
}

/** Asks before the last swiss round of a pod is deleted. */
export function ResetRoundModal({ tournamentId, draftId, pod, podMatches, onClose, onDone }: Props) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const round = lastRound(podMatches);
  const reported = countReported(podMatches.filter((m) => m.swiss_round === round));

  const close = () => {
    if (!sending) onClose();
  };

  // The round is gone (reset in another window): nothing is left to confirm.
  // Not while our own reset is on its way; that closes the dialog itself.
  const gone = pod !== null && round === 0;
  useEffect(() => {
    if (gone && !sending) onClose();
  }, [gone, sending, onClose]);

  // Sends force only for results the admin was shown. If the server counts
  // more (the tab is behind), its 409 is shown here and nothing is retried.
  const confirm = async () => {
    if (!pod) return;
    setSending(true);
    setError(null);
    try {
      try {
        await apiFetch(`/tournaments/${tournamentId}/drafts/${draftId}/pods/${pod.id}/reset-round`, {
          method: "POST",
          body: JSON.stringify({ force: reported > 0 }),
        });
      } catch (e) {
        setError(describeFailure(e, t("rescue.resetRoundFailed"), t));
        return;
      }
      await onDone();
      onClose();
    } finally {
      setSending(false);
    }
  };

  return (
    <Modal opened={pod !== null} onClose={close} title={t("rescue.resetRoundTitle")}
      fullScreen={isMobile} centered>
      {pod && (
        <Stack gap="md">
          <Text>{t("rescue.resetRoundText", { round, pod: pod.pod_number })}</Text>
          {reported > 0 && (
            <Alert color="red" icon={<IconAlertCircle size={20} />}>
              {t("rescue.resetRoundReported", { count: reported })}
            </Alert>
          )}
          {error && (
            <Alert color="red" icon={<IconAlertCircle size={20} />}>{error}</Alert>
          )}
          <Group justify="flex-end" gap="sm">
            <Button variant="default" disabled={sending} onClick={close}>
              {t("common.cancel")}
            </Button>
            <Button color="red" loading={sending} onClick={confirm}>
              {t("rescue.reset")}
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}
