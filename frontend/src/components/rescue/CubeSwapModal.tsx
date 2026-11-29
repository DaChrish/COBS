import { useState } from "react";
import { Alert, Button, Group, Modal, Select, Stack, Text } from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { apiFetch } from "../../api/client";
import type { Draft, Pod, TournamentCube } from "../../api/types";
import { useIsMobile } from "../../hooks/useIsMobile";
import { describeFailure } from "../../utils/errors";

interface Props {
  tournamentId: string;
  draft: Draft | null;
  /** The pod that gets another cube; null keeps the dialog closed. */
  pod: Pod | null;
  /** All cubes of the tournament. */
  cubes: TournamentCube[];
  /** Cubes that pods of earlier drafts played. */
  playedCubeIds: Set<string>;
  onClose: () => void;
  /** Reload after the change; the dialog closes once it is done. */
  onDone: () => Promise<unknown>;
}

/** Gives a pod another cube; a pod of the same draft that had it gets this pod's cube. */
export function CubeSwapModal({ tournamentId, draft, pod, cubes, playedCubeIds, onClose, onDone }: Props) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const [cubeId, setCubeId] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const otherPods = (draft?.pods ?? []).filter((p) => p.id !== pod?.id);
  const podWithCube = (id: string) => otherPods.find((p) => p.cube_id === id);
  const options = cubes
    .filter((c) => c.cube_id !== pod?.cube_id)
    .map((c) => {
      const other = podWithCube(c.cube_id);
      const suffix = other
        ? t("rescue.cubeInPod", { pod: other.pod_number })
        : playedCubeIds.has(c.cube_id) ? t("rescue.cubePlayed") : "";
      return { value: c.cube_id, label: suffix ? `${c.cube_name} ${suffix}` : c.cube_name };
    });
  const swapped = cubeId ? podWithCube(cubeId) : undefined;

  const close = () => {
    if (!sending) onClose();
  };

  const confirm = async () => {
    if (!draft || !pod || !cubeId) return;
    setSending(true);
    setError(null);
    try {
      try {
        await apiFetch(`/tournaments/${tournamentId}/drafts/${draft.id}/pods/${pod.id}`, {
          method: "PATCH",
          body: JSON.stringify({ cube_id: cubeId }),
        });
      } catch (e) {
        setError(describeFailure(e, t("rescue.swapFailed"), t));
        return;
      }
      await onDone();
      onClose();
    } finally {
      setSending(false);
    }
  };

  return (
    <Modal opened={pod !== null} onClose={close}
      title={pod ? t("rescue.swapTitle", { pod: pod.pod_number, cube: pod.cube_name }) : ""}
      fullScreen={isMobile} centered>
      {pod && (
        <Stack gap="md">
          <Select label={t("rescue.newCube")} data={options} value={cubeId}
            onChange={setCubeId} disabled={sending} />
          {swapped && (
            <Text size="sm">{t("rescue.swapNote", { other: swapped.pod_number, cube: pod.cube_name })}</Text>
          )}
          {error && (
            <Alert color="red" icon={<IconAlertCircle size={20} />}>{error}</Alert>
          )}
          <Group justify="flex-end" gap="sm">
            <Button variant="default" disabled={sending} onClick={close}>
              {t("common.cancel")}
            </Button>
            <Button loading={sending} disabled={cubeId === null} onClick={confirm}>
              {t("rescue.swap")}
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}
