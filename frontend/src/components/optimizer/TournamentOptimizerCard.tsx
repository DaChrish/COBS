import { useEffect, useState } from "react";
import { Alert, Badge, Button, Center, Group, Loader, Modal, Paper, Stack, Text, Title } from "@mantine/core";
import { IconAlertTriangle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { apiFetch } from "../../api/client";
import type { TournamentOptimizerConfig } from "../../api/types";
import { useApi } from "../../hooks/useApi";
import { useIsMobile } from "../../hooks/useIsMobile";
import { describeFailure } from "../../utils/errors";
import { notifyError, notifySuccess } from "../../utils/notify";
import { OptimizerFields } from "./OptimizerFields";
import { sameValues, toForm, toValues, type OptimizerForm } from "./form";

/**
 * The tournament's optimizer values for the admin: edit and save them, or
 * go back to the server's defaults. They take effect from the next draft.
 */
export function TournamentOptimizerCard({ tournamentId }: { tournamentId: string }) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const path = `/tournaments/${tournamentId}/optimizer-config`;
  const { data, error, loading, refetch } = useApi<TournamentOptimizerConfig>(path);
  const [form, setForm] = useState<OptimizerForm | null>(null);
  // A new key remounts the fields, so text still being typed ("5.") goes
  // when the values are replaced, even by the same number.
  const [formKey, setFormKey] = useState(0);
  const [busy, setBusy] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const replaceForm = (next: OptimizerForm) => {
    setForm(next);
    setFormKey((k) => k + 1);
  };

  // The first answer fills the fields; later ones (after a save) must not
  // overwrite what the admin is typing.
  useEffect(() => {
    if (data && form === null) replaceForm(toForm(data.values));
  }, [data, form]);

  const values = form ? toValues(form) : null;
  const canSave = !!data && values !== null && !sameValues(values, data.values);

  const save = async () => {
    if (!values) return;
    setBusy(true);
    try {
      const res = await apiFetch<TournamentOptimizerConfig>(path, {
        method: "PUT",
        body: JSON.stringify(values),
      });
      replaceForm(toForm(res.values));
      notifySuccess(t("optimizerConfig.saved"));
      await refetch();
    } catch (e) {
      notifyError(describeFailure(e, t("optimizerConfig.saveFailed"), t));
    } finally {
      setBusy(false);
    }
  };

  const reset = async () => {
    setBusy(true);
    try {
      const res = await apiFetch<TournamentOptimizerConfig>(path, { method: "DELETE" });
      replaceForm(toForm(res.values));
      setConfirmOpen(false);
      notifySuccess(t("optimizerConfig.saved"));
      await refetch();
    } catch (e) {
      notifyError(describeFailure(e, t("optimizerConfig.saveFailed"), t));
    } finally {
      setBusy(false);
    }
  };

  const closeConfirm = () => {
    if (!busy) setConfirmOpen(false);
  };

  return (
    <Paper withBorder p="md">
      <Stack gap="sm">
        <Group gap="sm" wrap="wrap">
          <Title order={4}>{t("optimizerConfig.title")}</Title>
          {data && (data.is_default ? (
            <Badge color="gray">{t("optimizerConfig.badgeDefault")}</Badge>
          ) : (
            <Badge color="blue">{t("optimizerConfig.badgeCustom")}</Badge>
          ))}
        </Group>
        <Text size="sm" c="dimmed">{t("optimizerConfig.appliesNext")}</Text>
        {error && (
          // useApi hands over the reason as text, so the action goes in front here.
          <Alert color="red" icon={<IconAlertTriangle size={16} />}>
            {`${t("optimizerConfig.loadFailed")}: ${error}`}
          </Alert>
        )}
        {loading && (
          <Center>
            <Loader size="sm" />
          </Center>
        )}
        {data && form && (
          <>
            <OptimizerFields
              key={formKey}
              value={form}
              defaults={data.defaults}
              onChange={setForm}
              disabled={busy}
            />
            <Group gap="sm" wrap="wrap">
              <Button onClick={save} disabled={!canSave || busy} loading={busy && !confirmOpen}>
                {t("optimizerConfig.save")}
              </Button>
              {!data.is_default && (
                <Button variant="subtle" color="red" onClick={() => setConfirmOpen(true)} disabled={busy}>
                  {t("optimizerConfig.resetToDefault")}
                </Button>
              )}
            </Group>
          </>
        )}
      </Stack>

      <Modal opened={confirmOpen} onClose={closeConfirm} title={t("optimizerConfig.resetToDefault")} fullScreen={isMobile}>
        <Stack>
          <Text>{t("optimizerConfig.resetConfirm")}</Text>
          <Group justify="flex-end" wrap="wrap">
            <Button variant="default" onClick={closeConfirm} disabled={busy}>
              {t("common.cancel")}
            </Button>
            <Button color="red" onClick={reset} loading={busy}>
              {t("optimizerConfig.reset")}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Paper>
  );
}
