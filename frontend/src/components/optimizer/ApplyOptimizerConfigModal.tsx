import { useEffect, useState } from "react";
import { Alert, Button, Center, Group, Loader, Modal, Select, Stack, Text } from "@mantine/core";
import { IconAlertTriangle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { apiFetch } from "../../api/client";
import type { OptimizerValues, Tournament, TournamentOptimizerConfig } from "../../api/types";
import { useIsMobile } from "../../hooks/useIsMobile";
import { describeFailure } from "../../utils/errors";
import { notifySuccess } from "../../utils/notify";
import { NUMERIC_KEYS } from "./form";

/** All eight fields, the formula last. */
const KEYS: readonly (keyof OptimizerValues)[] = [...NUMERIC_KEYS, "avoid_penalty_formula"];

/**
 * Puts a set of optimizer values tried in the playground into a tournament,
 * after showing what changes against the tournament's current values.
 */
export function ApplyOptimizerConfigModal({ opened, values, tournaments, initialTournamentId, onClose }: {
  opened: boolean;
  values: OptimizerValues;
  tournaments: Tournament[];
  initialTournamentId: string | null;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  // Only a tournament on offer can be preselected (casual ones are not).
  const initialTarget = tournaments.some((tm) => tm.id === initialTournamentId && !tm.is_casual)
    ? initialTournamentId
    : null;
  const [target, setTarget] = useState<string | null>(initialTarget);
  const [current, setCurrent] = useState<TournamentOptimizerConfig | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  // Each opening starts from the tournament the caller suggests.
  useEffect(() => {
    if (opened) {
      setTarget(initialTarget);
      setSaveError(null);
    }
  }, [opened, initialTarget]);

  useEffect(() => {
    setCurrent(null);
    setLoadError(null);
    if (!opened || !target) return;
    // An answer for an earlier choice is dropped.
    let stale = false;
    apiFetch<TournamentOptimizerConfig>(`/tournaments/${target}/optimizer-config`)
      .then((res) => { if (!stale) setCurrent(res); })
      .catch((e) => { if (!stale) setLoadError(describeFailure(e, t("optimizerConfig.loadFailed"), t)); });
    return () => { stale = true; };
  }, [opened, target]);

  const loading = !!target && !current && !loadError;
  const targetName = tournaments.find((tm) => tm.id === target)?.name ?? "";

  const apply = async () => {
    if (!target || !current) return;
    setSending(true);
    setSaveError(null);
    try {
      await apiFetch<TournamentOptimizerConfig>(`/tournaments/${target}/optimizer-config`, {
        method: "PUT",
        body: JSON.stringify(values),
      });
      notifySuccess(t("optimizerConfig.applied", { name: targetName }));
      onClose();
    } catch (e) {
      setSaveError(describeFailure(e, t("optimizerConfig.saveFailed"), t));
    } finally {
      setSending(false);
    }
  };

  const close = () => {
    if (!sending) onClose();
  };

  const options = tournaments
    .filter((tm) => !tm.is_casual)
    .map((tm) => ({
      value: tm.id,
      label: tm.status === "FINISHED" ? `${tm.name} ${t("optimizerConfig.finishedSuffix")}` : tm.name,
    }));

  return (
    <Modal opened={opened} onClose={close} title={t("optimizerConfig.applyTitle")} fullScreen={isMobile}>
      <Stack>
        <Select
          label={t("optimizerConfig.applyTarget")}
          data={options}
          value={target}
          onChange={(v) => { setTarget(v); setSaveError(null); }}
          disabled={sending}
          searchable
        />
        {loadError && (
          <Alert color="red" icon={<IconAlertTriangle size={16} />}>{loadError}</Alert>
        )}
        {loading && (
          <Center data-testid="apply-loading">
            <Loader size="sm" />
          </Center>
        )}
        {current && (
          <Stack gap="xs">
            {current.is_default && <Text size="sm">{t("optimizerConfig.applyWasDefault")}</Text>}
            {KEYS.map((key) => {
              const changed = current.values[key] !== values[key];
              return (
                <Stack key={key} gap={0}>
                  <Text size="sm" style={{ overflowWrap: "anywhere" }}>{key}</Text>
                  <Text size="sm" {...(changed ? { fw: 700 } : { c: "dimmed" })}>
                    {t("optimizerConfig.applyRow", { old: current.values[key], new: values[key] })}
                  </Text>
                </Stack>
              );
            })}
          </Stack>
        )}
        {saveError && (
          <Alert color="red" icon={<IconAlertTriangle size={16} />}>{saveError}</Alert>
        )}
        <Group justify="flex-end" wrap="wrap">
          <Button variant="default" onClick={close} disabled={sending}>
            {t("common.cancel")}
          </Button>
          <Button onClick={apply} loading={sending} disabled={!target || !current || sending}>
            {t("optimizerConfig.applyConfirm")}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
