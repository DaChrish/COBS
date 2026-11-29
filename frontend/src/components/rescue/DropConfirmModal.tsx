import { Alert, Button, Group, Modal, Stack, Text } from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { useIsMobile } from "../../hooks/useIsMobile";

interface Props {
  opened: boolean;
  playerName: string;
  /** The player drops themselves: they also get the RETURNED photo hint. */
  self: boolean;
  /** Mentions the RETURNED photo on a self-drop; off where there are no photos (casual). */
  showReturnedHint?: boolean;
  loading: boolean;
  error: string | null;
  onConfirm: () => void;
  onClose: () => void;
}

/** Asks before a drop and reminds that all cards go back to the admin. */
export function DropConfirmModal({
  opened, playerName, self, showReturnedHint = true, loading, error, onConfirm, onClose,
}: Props) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  // While the drop is on its way the dialog stays, so its outcome is seen.
  const close = () => {
    if (!loading) onClose();
  };

  return (
    <Modal
      opened={opened}
      onClose={close}
      title={self ? t("drop.titleSelf") : t("drop.titleAdmin", { name: playerName })}
      fullScreen={isMobile}
      centered
    >
      <Stack gap="md">
        <Text>{t("drop.cardsHint")}</Text>
        {self && showReturnedHint && <Text>{t("drop.returnedHint")}</Text>}
        {error && (
          <Alert color="red" icon={<IconAlertCircle size={20} />}>{error}</Alert>
        )}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" disabled={loading} onClick={close}>
            {t("common.cancel")}
          </Button>
          <Button color="red" loading={loading} onClick={onConfirm}>
            {self ? t("drop.confirmSelf") : t("drop.confirmAdmin")}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
