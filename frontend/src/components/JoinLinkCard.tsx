import { useEffect, useState } from "react";
import { Alert, Button, Card, CopyButton, Group, Modal, Stack, Text, Title } from "@mantine/core";
import { IconAlertTriangle, IconCheck, IconCopy, IconRefresh } from "@tabler/icons-react";
import { QRCodeSVG } from "qrcode.react";
import { useTranslation } from "react-i18next";
import { apiFetch } from "../api/client";
import type { TournamentDetail } from "../api/types";
import { useIsMobile } from "../hooks/useIsMobile";
import { describeFailure } from "../utils/errors";

interface JoinLinkToken {
  join_token: string;
}

/**
 * The tournament's join link for the admin: a QR code to scan, the link to
 * copy, and a new link on demand (the old one stops working at once).
 */
export function JoinLinkCard({ tournament }: { tournament: TournamentDetail }) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const finished = tournament.status === "FINISHED";
  const [token, setToken] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [rotating, setRotating] = useState(false);
  const [rotateError, setRotateError] = useState<string | null>(null);

  useEffect(() => {
    if (finished) return;
    let current = true;
    setLoadError(null);
    apiFetch<JoinLinkToken>(`/tournaments/${tournament.id}/join-link`)
      .then((res) => {
        if (current) setToken(res.join_token);
      })
      .catch((e) => {
        if (current) setLoadError(describeFailure(e, t("joinLink.loadFailed"), t));
      });
    return () => {
      current = false;
    };
    // Not on a language change: the link stays the same.
  }, [tournament.id, finished]);

  const openConfirm = () => {
    setRotateError(null);
    setConfirmOpen(true);
  };

  const closeConfirm = () => {
    if (!rotating) setConfirmOpen(false);
  };

  const rotate = async () => {
    setRotating(true);
    setRotateError(null);
    try {
      const res = await apiFetch<JoinLinkToken>(`/tournaments/${tournament.id}/join-link/rotate`, {
        method: "POST",
      });
      setToken(res.join_token);
      setConfirmOpen(false);
    } catch (e) {
      setRotateError(describeFailure(e, t("joinLink.rotateFailed"), t));
    } finally {
      setRotating(false);
    }
  };

  const url = token ? `${window.location.origin}/join/${token}` : null;

  return (
    <Card withBorder padding="md">
      <Stack gap="sm">
        <Title order={4}>{t("joinLink.adminTitle")}</Title>
        {finished ? (
          <Text c="dimmed">{t("joinLink.adminFinished")}</Text>
        ) : loadError ? (
          <Alert color="red" icon={<IconAlertTriangle size={16} />}>
            {loadError}
          </Alert>
        ) : url ? (
          <>
            <QRCodeSVG value={url} size={200} style={{ maxWidth: "100%", height: "auto" }} />
            <Text size="sm" ff="monospace" style={{ wordBreak: "break-all" }}>
              {url}
            </Text>
            <Group gap="sm" wrap="wrap">
              <CopyButton value={url}>
                {({ copied, copy }) => (
                  <Button
                    variant="light"
                    color={copied ? "green" : undefined}
                    leftSection={copied ? <IconCheck size={16} /> : <IconCopy size={16} />}
                    onClick={copy}
                  >
                    {copied ? t("joinLink.copied") : t("joinLink.copy")}
                  </Button>
                )}
              </CopyButton>
              <Button variant="subtle" leftSection={<IconRefresh size={16} />} onClick={openConfirm}>
                {t("joinLink.rotate")}
              </Button>
            </Group>
          </>
        ) : null}
      </Stack>

      <Modal opened={confirmOpen} onClose={closeConfirm} title={t("joinLink.rotateTitle")} fullScreen={isMobile}>
        <Stack>
          {rotateError && (
            <Alert color="red" icon={<IconAlertTriangle size={16} />}>
              {rotateError}
            </Alert>
          )}
          <Text>{t("joinLink.rotateText")}</Text>
          <Group justify="flex-end" wrap="wrap">
            <Button variant="default" onClick={closeConfirm} disabled={rotating}>
              {t("common.cancel")}
            </Button>
            <Button color="red" onClick={rotate} loading={rotating}>
              {t("joinLink.rotate")}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Card>
  );
}
